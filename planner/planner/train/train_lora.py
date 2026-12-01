"""LoRA SFT for a local Qwen Planner (progress+report → subgoal/v1).

Recommended base: ``Qwen/Qwen2.5-3B-Instruct`` (or 7B if VRAM allows).
Requires Python 3.10–3.12 + CUDA torch for practical training; see requirements-train.txt.

Example::

    python -m planner.train.synth_data --episodes 128 --out planner/sft_data
    python -m planner.train.train_lora \\
        --model Qwen/Qwen2.5-3B-Instruct \\
        --data planner/sft_data/train.jsonl \\
        --eval planner/sft_data/valid.jsonl \\
        --out planner/outputs/qwen25-3b-planner-lora
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _require_train_stack():
    missing = []
    for mod in ('torch', 'transformers', 'datasets', 'peft', 'trl'):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        raise SystemExit(
            'Missing training deps: ' + ', '.join(missing) +
            '\nInstall with a CUDA Python 3.10–3.12 env:\n'
            '  pip install -r planner/train/requirements-train.txt\n'
            f'Current interpreter: {sys.executable} ({sys.version.split()[0]})'
        )


def _load_jsonl(path):
    rows = []
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description='Qwen LoRA SFT for Planner')
    parser.add_argument('--model', default='Qwen/Qwen2.5-3B-Instruct')
    parser.add_argument('--data', required=True, help='train.jsonl (messages chat format)')
    parser.add_argument('--eval', default=None, help='valid.jsonl')
    parser.add_argument('--out', default='planner/outputs/qwen-planner-lora')
    parser.add_argument('--epochs', type=float, default=2.0)
    parser.add_argument('--lr', type=float, default=2e-4)
    parser.add_argument('--batch', type=int, default=1)
    parser.add_argument('--grad-accum', type=int, default=8)
    parser.add_argument('--maxlen', type=int, default=2048)
    parser.add_argument('--lora-r', type=int, default=16)
    parser.add_argument('--lora-alpha', type=int, default=32)
    parser.add_argument('--bf16', action='store_true', default=True)
    parser.add_argument('--no-bf16', action='store_false', dest='bf16')
    args = parser.parse_args(argv)

    _require_train_stack()

    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from trl import SFTConfig, SFTTrainer

    train_rows = _load_jsonl(args.data)
    eval_rows = _load_jsonl(args.eval) if args.eval else None

    def to_text(row):
        # Prefer tokenizer chat template later; store messages for map.
        return {'messages': row['messages']}

    train_ds = Dataset.from_list([to_text(r) for r in train_rows])
    eval_ds = Dataset.from_list([to_text(r) for r in eval_rows]) if eval_rows else None

    tokenizer = AutoTokenizer.from_pretrained(args.model, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    dtype = torch.bfloat16 if args.bf16 and torch.cuda.is_available() else torch.float32
    model = AutoModelForCausalLM.from_pretrained(
        args.model,
        torch_dtype=dtype,
        device_map='auto' if torch.cuda.is_available() else None,
        trust_remote_code=True,
    )

    peft_config = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        lora_dropout=0.05,
        bias='none',
        task_type='CAUSAL_LM',
        target_modules=['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj'],
    )

    def formatting_func(example):
        # example may be batched or single depending on trl version
        msgs = example['messages']
        if isinstance(msgs, list) and msgs and isinstance(msgs[0], list):
            return [tokenizer.apply_chat_template(m, tokenize=False, add_generation_prompt=False)
                    for m in msgs]
        return tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=False)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    sft_args = SFTConfig(
        output_dir=str(out),
        num_train_epochs=args.epochs,
        learning_rate=args.lr,
        per_device_train_batch_size=args.batch,
        gradient_accumulation_steps=args.grad_accum,
        logging_steps=10,
        save_steps=100,
        eval_strategy='steps' if eval_ds is not None else 'no',
        eval_steps=100 if eval_ds is not None else None,
        bf16=bool(args.bf16 and torch.cuda.is_available()),
        max_length=args.maxlen,
        report_to=[],
    )

    trainer_kwargs = dict(
        model=model,
        args=sft_args,
        train_dataset=train_ds,
        peft_config=peft_config,
        processing_class=tokenizer,
    )
    # trl API drift: formatting_func vs dataset text field
    try:
        trainer = SFTTrainer(formatting_func=formatting_func, eval_dataset=eval_ds, **trainer_kwargs)
    except TypeError:
        trainer = SFTTrainer(**trainer_kwargs)
        # Fallback: map to text column
        def map_text(ex):
            return {'text': tokenizer.apply_chat_template(
                ex['messages'], tokenize=False, add_generation_prompt=False)}
        trainer.train_dataset = train_ds.map(map_text)
        if eval_ds is not None:
            trainer.eval_dataset = eval_ds.map(map_text)

    trainer.train()
    trainer.save_model(str(out))
    tokenizer.save_pretrained(str(out))
    meta = {
        'base_model': args.model,
        'adapter_dir': str(out.resolve()),
        'n_train': len(train_rows),
        'n_eval': len(eval_rows or []),
    }
    (out / 'train_meta.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
    print(json.dumps(meta, indent=2))
    print('Serve with vLLM/Ollama after merging, or load adapter in transformers.')
    print('Eval: python -m tripartite.evaluate --role planner --data planner/sft_data/valid.jsonl '
          f'--base-url http://127.0.0.1:8000/v1 --model {args.model}')


if __name__ == '__main__':
    main()

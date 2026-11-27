#!/usr/bin/env bash
# Chạy lần lượt các lần fine-tune rồi chấm mọi model trên cùng các tập test. Chạy từ thư mục gốc của repo.
set -u
P=.venv/Scripts/python
export PYTHONUTF8=1
mkdir -p model/vietocr experiments/scores
train() { # tên, tệp train, tệp val, số vòng, lr
  echo "=== train $1 ($(date +%H:%M))"
  $P -m scripts.finetune --root . --train "$2" --val "$3" --iters "$4" --lr "$5" --name "$1" --export "model/vietocr/$1.pth" \
    > "model/vietocr/$1.out" 2>&1
  tail -1 "model/vietocr/$1.out"
  rm -rf "train_$1" "valid_$1"
}
train real1500 experiments/lists/real_train.txt experiments/lists/real_val.txt 1500 1e-4
train mix1500 experiments/lists/mix_train.txt experiments/lists/mix_val.txt 1500 1e-4
train mix3000 experiments/lists/mix_train.txt experiments/lists/mix_val.txt 3000 1e-4
train mix1500lr3 experiments/lists/mix_train.txt experiments/lists/mix_val.txt 1500 3e-4
for model in base model/vietocr/real1500.pth model/vietocr/mix1500.pth model/vietocr/mix3000.pth \
             model/vietocr/mix1500lr3.pth; do
  weights=""; [ "$model" != base ] && weights="--weights $model"
  for set in real_test real_test_scan syn_test; do
    echo "$model $set $($P -m scripts.score experiments/lists/$set.txt --root . --quiet $weights 2>/dev/null | tail -1)"
  done
  echo "$model sample $($P -m scripts.score out/sample-p1/truth.txt --quiet $weights 2>/dev/null | tail -1)"
done | tee experiments/scores/all.txt
echo "=== xong ($(date +%H:%M))"

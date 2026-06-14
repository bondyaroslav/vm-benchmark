# vm_benchmark — Інструмент для вимірювання overhead VM

## Структура проєкту

```
vm_benchmark/
├── bench.py          # головна утиліта вимірювання (з курсової роботи)
├── cpu_workload.py   # навантаження яке вимірюємо (SHA256)
├── compare.py        # порівняння результатів native vs VM
├── run_experiment.sh # зручний скрипт запуску
└── results/          # тут зберігаються JSON звіти (створюється автоматично)
```

## Як запустити

### 1. На Mac (нативно)
```bash
bash run_experiment.sh native
```

### 2. Всередині VM (Ubuntu)
Скопіюй папку у VM і запусти:
```bash
bash run_experiment.sh vm
```

### 3. Порівняння результатів
Після обох запусків, скопіюй `results/vm.report.json` з VM на Mac і запусти:
```bash
python3 compare.py results/native.report.json results/vm.report.json
```

## Або вручну (без run_experiment.sh)

```bash
# Нативно
python3 bench.py --repeats 10 --label native --output-dir results -- python3 cpu_workload.py

# У VM
python3 bench.py --repeats 10 --label vm --output-dir results -- python3 cpu_workload.py
```

## Формула Overhead%

```
Overhead% = ((T_vm - T_native) / T_native) * 100%
```

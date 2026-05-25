#!/bin/bash
# run_experiment.sh — run benchmark and save results (native or inside VM)
#
# Usage:
#   On Mac:  bash run_experiment.sh native
#   In VM:   bash run_experiment.sh vm

LABEL=${1:-"bench"}
REPEATS=10
OUTPUT_DIR="results"

echo "========================================="
echo "  Label   : $LABEL"
echo "  Repeats : $REPEATS"
echo "========================================="

if [ ! -f "bench.py" ]; then
    echo "Error: bench.py not found in current directory"
    exit 1
fi

if [ ! -f "cpu_workload.py" ]; then
    echo "Error: cpu_workload.py not found"
    exit 1
fi

mkdir -p "$OUTPUT_DIR"

python3 bench.py \
    --repeats "$REPEATS" \
    --label "$LABEL" \
    --output-dir "$OUTPUT_DIR" \
    -- python3 cpu_workload.py

echo ""
echo "Result saved to: $OUTPUT_DIR/$LABEL.report.json"

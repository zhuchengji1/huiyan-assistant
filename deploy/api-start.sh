#!/bin/sh
set -eu
mkdir -p /data/course803
for item in model retrieval rerank memory chat-policy retrieval-policy performance; do
    if [ -f "/config/$item.json" ]; then cp "/config/$item.json" "/data/$item.json"; fi
done
for item in bank.json paper-recalls.json; do
    if [ -f "/materials/seed/$item" ]; then cp "/materials/seed/$item" "/data/course803/$item"; fi
done
if [ -d /materials/seed/exam-originals ]; then
    mkdir -p /data/course803/exam-originals
    cp -a /materials/seed/exam-originals/. /data/course803/exam-originals/
fi
touch /data/course803/active
exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8791

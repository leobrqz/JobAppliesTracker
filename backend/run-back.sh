#!/bin/bash
echo "Iniciando backend..."
echo uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
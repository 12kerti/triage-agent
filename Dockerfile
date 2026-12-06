FROM python:3.12-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Expose FastAPI port
EXPOSE 8000

# Run FastAPI server (runbooks are indexed on first request using the LLM_API_KEY)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

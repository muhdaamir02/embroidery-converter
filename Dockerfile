# Use official lightweight Python
FROM python:3.10-slim

# Install system dependencies (Ghostscript for AI/EPS)
RUN apt-get update && apt-get install -y \
    ghostscript \
    && rm -rf /var/lib/apt/lists/*

# Set workdir
WORKDIR /app

# Copy project files
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Streamlit will run on port 8501 by default
EXPOSE 8501

# Entrypoint
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]

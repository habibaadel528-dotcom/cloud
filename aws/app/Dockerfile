# CS489 prediction API as a container image (pushed to Amazon ECR, run on ECS Fargate)
FROM public.ecr.aws/docker/library/python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-demo.txt .
RUN pip install --no-cache-dir -r requirements-demo.txt
COPY app.py index.html model_proposed.txt ./
EXPOSE 80
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost/health',timeout=3)"
CMD ["gunicorn", "-w", "2", "-b", "0.0.0.0:80", "--access-logfile", "-", "--error-logfile", "-", "app:app"]

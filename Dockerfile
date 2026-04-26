FROM python:3.10-slim

# 设置工作目录
WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y \
    build-essential \
    libgl1-mesa-glx \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    && rm -rf /var/lib/apt/lists/*

# 复制依赖文件
COPY requirements.txt .

# 安装Python依赖
RUN pip install --no-cache-dir -r requirements.txt

# 复制项目代码
COPY pdfslice/ ./pdfslice/
COPY main.py .
COPY .env.example .env

# 创建数据目录
RUN mkdir -p /tmp/pdfslice/output /tmp/pdfslice/temp

# 暴露端口
EXPOSE 8000

# 设置环境变量
ENV PYTHONUNBUFFERED=1
ENV LOG_LEVEL=INFO

# 启动命令
CMD ["python", "main.py", "--host", "0.0.0.0", "--port", "8000"]

# ==============================================================================
# Dockerfile for riscv-secure-aes Artifact Evaluation & Verification Environment
# Automotive Dual-Compliance RISC-V AES-256 SoC (ISO 26262-5 ASIL-D & ISO/SAE 21434)
# ==============================================================================
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV TZ=UTC

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    clang \
    gcc \
    g++ \
    make \
    cmake \
    git \
    curl \
    wget \
    ca-certificates \
    iverilog \
    verilator \
    yosys \
    z3 \
    gcc-riscv64-unknown-elf \
    python3 \
    python3-pip \
    python3-dev \
    python3-venv \
    && rm -rf /var/lib/apt/lists/*

RUN ln -sf /usr/bin/python3 /usr/bin/python

WORKDIR /workspace

COPY requirements.txt /tmp/requirements.txt
RUN pip3 install --no-cache-dir --break-system-packages --upgrade pip setuptools wheel && \
    pip3 install --no-cache-dir --break-system-packages -r /tmp/requirements.txt cryptography

COPY . /workspace

ENV PYTHONPATH="/workspace:${PYTHONPATH}"

CMD ["python3", "run_all_tests.py"]

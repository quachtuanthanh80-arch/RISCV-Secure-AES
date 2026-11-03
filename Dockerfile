# ==============================================================================
# Dockerfile for RISCV-Secure-MAC Artifact Evaluation & Verification Environment
# Reproducible IEEE/ACM Hardware Verification & Research Workspace Container
# ==============================================================================
FROM ubuntu:22.04

# Prevent interactive prompts during package installation
ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV TZ=UTC

# 1. Install System Dependencies, EDA Tools, C++ Toolchain & Python Runtime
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
    # Digital Logic Simulators
    iverilog \
    verilator \
    gtkwave \
    # Python Environment
    python3 \
    python3-pip \
    python3-dev \
    python3-venv \
    # LaTeX & Paper Compilation Utilities
    texlive-latex-base \
    texlive-latex-extra \
    texlive-fonts-recommended \
    texlive-science \
    latexmk \
    ghostscript \
    && rm -rf /var/lib/apt/lists/*

# Set up Python alias
RUN ln -sf /usr/bin/python3 /usr/bin/python

# 2. Set Working Directory
WORKDIR /workspace

# 3. Install Python Dependencies from requirements.txt
COPY requirements.txt /tmp/requirements.txt
RUN pip3 install --no-cache-dir --upgrade pip setuptools wheel && \
    pip3 install --no-cache-dir -r /tmp/requirements.txt

# 4. Copy Repository Source Code into Container
COPY . /workspace

# 5. Environment Variables
ENV PYTHONPATH="/workspace:${PYTHONPATH}"

# Default Command: Run Complete 18-Suite Verification Regression
CMD ["python3", "run_all_tests.py"]

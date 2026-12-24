import os

# Transformers would otherwise download and run optional speed-up code for Qwen3.5 from the Hub,
# which crashes on Windows. Set USE_HUB_KERNELS=YES to try it on Linux.
os.environ.setdefault("USE_HUB_KERNELS", "NO")

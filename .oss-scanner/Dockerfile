# Image for Anthropic's OSS Scanner (github.com/anthropics/oss-scanner). The scanner builds it
# with the checkout as context and then audits /src with no network, so the test dependencies,
# the compiled build and the reference demanglers are all made here. Installs go through
# tools/ci-install.sh, by hash from uv.lock, as in CI.
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# The toolchains CI's differential job uses: llvm-cxxfilt, llvm-undname and c++filt answer
# directly, cargo and llvm-dev build the Rust and Swift references below.
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl git build-essential clang llvm llvm-dev binutils cargo \
    && rm -rf /var/lib/apt/lists/*

COPY . /src
WORKDIR /src

RUN tools/ci-install.sh test format compile

# The mypyc build PyPI ships for CPython, kept beside the editable install rather than over it.
RUN HATCH_BUILD_HOOK_ENABLE_CUSTOM=true uv build --wheel --offline --no-build-isolation \
      --python "$(command -v python)" --out-dir /tmp/wheel \
    && uv pip install --offline --no-deps --target /opt/compiled /tmp/wheel/*.whl \
    && rm -rf /tmp/wheel build

RUN cargo build --release --locked --manifest-path tools/rustc-demangle-reference/Cargo.toml \
    && tools/swift-demangle-reference/build.sh \
    && tools/cplus-dem-reference/build.sh

# A failing test must not fail the image; the log shows it.
RUN python -m pytest -q -p no:cacheprovider -x tests/test_limits.py tests/test_concurrency.py \
    || echo "WARNING: pytest reported failures"

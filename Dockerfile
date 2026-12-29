FROM rust:1-trixie

ARG ENGINE_REPO=https://github.com/2zvh/luraph.git
ARG ENGINE_COMMIT=7396bf4ad078b23a1b493f17f3a975af31165dab

ENV DEOB_ROOT=/opt/luraph \
    DEOB_BIN=/opt/luraph/src/native/target/release/luraph-deob \
    LUAU_BIN=/opt/luraph/src/bin/linux-x86_64/luau \
    LUAU_AST_BIN=/opt/luraph/src/bin/linux-x86_64/luau-ast \
    DEOB_152_ROOT=/opt/luraph152 \
    DEOB_152_ENTRY=/opt/luraph152/deob.js \
    LUAU_152_BIN=/opt/luraph152/bin/luau \
    LUAU_152_AST_BIN=/opt/luraph152/bin/luau-ast \
    NODE_BIN=node \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=10000

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git passwd python3 python3-aiohttp nodejs unzip unar \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/luraph
COPY patch_engine.py /tmp/patch_engine.py
RUN git clone --filter=blob:none "$ENGINE_REPO" /opt/luraph \
    && git -C /opt/luraph checkout --detach "$ENGINE_COMMIT" \
    && python3 /tmp/patch_engine.py --engine-root /opt/luraph --expected-commit "$ENGINE_COMMIT" \
    && chmod +x /opt/luraph/src/bin/linux-x86_64/luau /opt/luraph/src/bin/linux-x86_64/luau-ast \
    && cargo test --release --manifest-path /opt/luraph/src/native/Cargo.toml \
    && cargo build --release --manifest-path /opt/luraph/src/native/Cargo.toml

# The uploaded v15.2 package is a ZIP containing its original RAR payload.
# Extract it at image-build time, then apply conservative Linux memory limits.
COPY luraph152.zip /tmp/luraph152-upload.zip
RUN mkdir -p /tmp/luraph152-outer /tmp/luraph152-unpacked /opt/luraph152 \
    && unzip -q /tmp/luraph152-upload.zip -d /tmp/luraph152-outer \
    && RAR_ARCHIVE="$(find /tmp/luraph152-outer -type f -iname '*.rar' -print -quit)" \
    && test -n "$RAR_ARCHIVE" \
    && unar -q -o /tmp/luraph152-unpacked "$RAR_ARCHIVE" \
    && test -f /tmp/luraph152-unpacked/s/deob.js \
    && cp -a /tmp/luraph152-unpacked/s/. /opt/luraph152/ \
    && chmod +x /opt/luraph152/bin/luau /opt/luraph152/bin/luau-ast \
    && sed -i 's/^const MEMORY_MIB = 768;$/const MEMORY_MIB = 384;/; s/^const PRIMARY_MEMORY_MIB = 1024;$/const PRIMARY_MEMORY_MIB = 384;/' /opt/luraph152/src/lift-candidates.js \
    && grep -q '^const MEMORY_MIB = 384;
COPY bot.py /app/bot.py
COPY engine_quality.py /app/engine_quality.py
COPY sample_regression.py /app/sample_regression.py
COPY patch_engine.py /app/patch_engine.py
COPY tests /app/tests
RUN python3 -m py_compile /app/bot.py /app/engine_quality.py /app/sample_regression.py /app/patch_engine.py \
    && python3 -m unittest discover -s /app/tests -v \
    && useradd --create-home --uid 10001 app \
    && chmod -R a+rX /opt/luraph \
    && chown -R app:app /app
USER app

EXPOSE 10000
CMD ["python3", "-u", "/app/bot.py"]
 /opt/luraph152/src/lift-candidates.js \
    && grep -q '^const PRIMARY_MEMORY_MIB = 384;
COPY bot.py /app/bot.py
COPY engine_quality.py /app/engine_quality.py
COPY sample_regression.py /app/sample_regression.py
COPY patch_engine.py /app/patch_engine.py
COPY tests /app/tests
RUN python3 -m py_compile /app/bot.py /app/engine_quality.py /app/sample_regression.py /app/patch_engine.py \
    && python3 -m unittest discover -s /app/tests -v \
    && useradd --create-home --uid 10001 app \
    && chmod -R a+rX /opt/luraph \
    && chown -R app:app /app
USER app

EXPOSE 10000
CMD ["python3", "-u", "/app/bot.py"]
 /opt/luraph152/src/lift-candidates.js \
    && node --check /opt/luraph152/deob.js \
    && find /opt/luraph152/core /opt/luraph152/src -name '*.py' -type f -print0 | xargs -0 python3 -m py_compile \
    && rm -rf /tmp/luraph152-outer /tmp/luraph152-unpacked /tmp/luraph152-upload.zip

WORKDIR /app
COPY bot.py /app/bot.py
COPY engine_quality.py /app/engine_quality.py
COPY sample_regression.py /app/sample_regression.py
COPY patch_engine.py /app/patch_engine.py
COPY tests /app/tests
RUN python3 -m py_compile /app/bot.py /app/engine_quality.py /app/sample_regression.py /app/patch_engine.py \
    && python3 -m unittest discover -s /app/tests -v \
    && useradd --create-home --uid 10001 app \
    && chmod -R a+rX /opt/luraph \
    && chown -R app:app /app
USER app

EXPOSE 10000
CMD ["python3", "-u", "/app/bot.py"]

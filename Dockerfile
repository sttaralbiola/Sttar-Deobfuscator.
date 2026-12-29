FROM rust:1-trixie

ARG ENGINE_REPO=https://github.com/2zvh/luraph.git
ARG ENGINE_COMMIT=7396bf4ad078b23a1b493f17f3a975af31165dab

ENV DEOB_ROOT=/opt/luraph \
    DEOB_BIN=/opt/luraph/src/native/target/release/luraph-deob \
    LUAU_BIN=/opt/luraph/src/bin/linux-x86_64/luau \
    LUAU_AST_BIN=/opt/luraph/src/bin/linux-x86_64/luau-ast \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=10000

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git passwd python3 python3-aiohttp \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/luraph
COPY patch_engine.py /tmp/patch_engine.py
RUN git clone --filter=blob:none "$ENGINE_REPO" /opt/luraph \
    && git -C /opt/luraph checkout --detach "$ENGINE_COMMIT" \
    && python3 /tmp/patch_engine.py --engine-root /opt/luraph --expected-commit "$ENGINE_COMMIT" \
    && chmod +x /opt/luraph/src/bin/linux-x86_64/luau /opt/luraph/src/bin/linux-x86_64/luau-ast \
    && cargo test --release --manifest-path /opt/luraph/src/native/Cargo.toml \
    && cargo build --release --manifest-path /opt/luraph/src/native/Cargo.toml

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

FROM rust:1-trixie

ARG ENGINE_REPO=https://github.com/2zvh/luraph.git
ARG ENGINE_COMMIT=7396bf4ad078b23a1b493f17f3a975af31165dab

ENV DEOB_ROOT=/opt/luraph
ENV DEOB_BIN=/opt/luraph/src/native/target/release/luraph-deob
ENV LUAU_BIN=/opt/luraph/src/bin/linux-x86_64/luau
ENV LUAU_AST_BIN=/opt/luraph/src/bin/linux-x86_64/luau-ast
ENV DEOB_152_ROOT=/opt/luraph152
ENV DEOB_152_ENTRY=/opt/luraph152/deob.js
ENV LUAU_152_BIN=/opt/luraph152/bin/luau
ENV LUAU_152_AST_BIN=/opt/luraph152/bin/luau-ast
ENV NODE_BIN=node
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PORT=10000

# Add Debian's non-free component only for the RAR extraction utility.
RUN if [ -f /etc/apt/sources.list.d/debian.sources ]; then sed -i 's/^Components: main$/Components: main contrib non-free non-free-firmware/' /etc/apt/sources.list.d/debian.sources; elif [ -f /etc/apt/sources.list ]; then sed -i 's/^deb \(.*\) main$/deb \1 main contrib non-free non-free-firmware/' /etc/apt/sources.list; fi \
    && apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git passwd python3 python3-aiohttp nodejs unzip unrar \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/luraph
COPY patch_engine.py /tmp/patch_engine.py
RUN git clone --filter=blob:none "$ENGINE_REPO" /opt/luraph \
    && git -C /opt/luraph checkout --detach "$ENGINE_COMMIT" \
    && python3 /tmp/patch_engine.py --engine-root /opt/luraph --expected-commit "$ENGINE_COMMIT" \
    && chmod +x /opt/luraph/src/bin/linux-x86_64/luau /opt/luraph/src/bin/linux-x86_64/luau-ast \
    && cargo test --release --manifest-path /opt/luraph/src/native/Cargo.toml \
    && cargo build --release --manifest-path /opt/luraph/src/native/Cargo.toml

# v15.2 source is nested in RAR. Extract it with the full RAR decoder.
# Its Luau executables are Windows-only, so copy the matching Linux tools
# from the separately supplied v15.1 bundle (same Luau CLI/AST interface).
COPY luraph152.zip /tmp/luraph152-upload.zip
COPY Luraph_v15_1_Deobfuscator_Fixed_All_Errors.zip /tmp/luraph151-upload.zip
RUN mkdir -p /tmp/v152-outer /tmp/v152-files /tmp/v151-outer /tmp/v151-files /opt/luraph152 \
    && unzip -q /tmp/luraph152-upload.zip -d /tmp/v152-outer \
    && V152_RAR="$(find /tmp/v152-outer -type f -iname '*.rar' -print -quit)" \
    && test -n "$V152_RAR" \
    && unrar x -o+ -idq "$V152_RAR" /tmp/v152-files/ \
    && test -f /tmp/v152-files/s/deob.js \
    && cp -a /tmp/v152-files/s/. /opt/luraph152/ \
    && unzip -q /tmp/luraph151-upload.zip -d /tmp/v151-outer \
    && V151_RAR="$(find /tmp/v151-outer -type f -iname '*.rar' -print -quit)" \
    && test -n "$V151_RAR" \
    && unrar x -o+ -idq "$V151_RAR" /tmp/v151-files/ \
    && test -s /tmp/v151-files/v15_tool_attempt_source/bin/luau \
    && test -s /tmp/v151-files/v15_tool_attempt_source/bin/luau-ast \
    && mkdir -p /opt/luraph152/bin \
    && install -m 0755 /tmp/v151-files/v15_tool_attempt_source/bin/luau /opt/luraph152/bin/luau \
    && install -m 0755 /tmp/v151-files/v15_tool_attempt_source/bin/luau-ast /opt/luraph152/bin/luau-ast \
    && install -m 0644 /tmp/v151-files/v15_tool_attempt_source/LICENSE /opt/luraph152/BINARY-SOURCE-LICENSE.txt \
    && sed -i 's/^const MEMORY_MIB = 768;$/const MEMORY_MIB = 384;/; s/^const PRIMARY_MEMORY_MIB = 1024;$/const PRIMARY_MEMORY_MIB = 384;/' /opt/luraph152/src/lift-candidates.js \
    && grep -q '^const MEMORY_MIB = 384;$' /opt/luraph152/src/lift-candidates.js \
    && grep -q '^const PRIMARY_MEMORY_MIB = 384;$' /opt/luraph152/src/lift-candidates.js \
    && node --check /opt/luraph152/deob.js \
    && node --check /opt/luraph152/src/lift-candidates.js \
    && find /opt/luraph152/core /opt/luraph152/src -name '*.py' -type f -print0 | xargs -0 python3 -m py_compile \
    && rm -rf /tmp/v152-outer /tmp/v152-files /tmp/v151-outer /tmp/v151-files /tmp/luraph152-upload.zip /tmp/luraph151-upload.zip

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

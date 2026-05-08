.PHONY: build-all build-go build-rust build-python build-nodejs build-dotnet \
        build-local build-local-go build-local-rust build-local-dotnet \
        setup-db clean check-env

# ── Build all servers (cross-compile for Raspberry Pi — linux/arm64) ───────
build-all: build-go build-rust build-python build-nodejs build-dotnet

build-go:
	cd servers/go && CGO_ENABLED=0 GOARCH=arm64 GOOS=linux \
		go build -ldflags="-s -w" -o server .

build-rust:
	cd servers/rust && cargo build --release \
		--target aarch64-unknown-linux-gnu

build-python:
	cd servers/python && python3 -m venv .venv && \
		.venv/bin/pip install --quiet --disable-pip-version-check -r requirements.txt

build-nodejs:
	cd servers/nodejs && npm ci

build-dotnet:
	cd servers/dotnet && dotnet publish -c Release \
		-r linux-arm64 --self-contained true \
		-p:PublishAot=true \
		-p:StripSymbols=false \
		-o publish

# ── Build for local machine (macOS — pipeline validation only) ─────────────
# Data produced is NOT valid for the paper. Use only to validate the harness.
build-local: build-local-go build-local-rust build-python build-nodejs build-local-dotnet

build-local-go:
	cd servers/go && CGO_ENABLED=0 go build -ldflags="-s -w" -o server .

build-local-rust:
	cd servers/rust && cargo build --release

build-local-dotnet:
	cd servers/dotnet && dotnet publish -c Release \
		--self-contained false \
		-o publish

# ── Database ───────────────────────────────────────────────────────────────
setup-db:
	python3 benchmark/setup_db.py

# ── Cleanup ────────────────────────────────────────────────────────────────
clean:
	rm -f servers/go/server
	rm -rf servers/rust/target/
	rm -rf servers/dotnet/publish/
	rm -rf servers/python/.venv/
	rm -rf servers/nodejs/node_modules/
	rm -f data/benchmark.db data/*.csv

# ── Environment check ──────────────────────────────────────────────────────
check-env:
	@echo "Checking required tools..."
	@command -v wrk      >/dev/null 2>&1 || { echo "ERROR: wrk not found";    exit 1; }
	@command -v python3  >/dev/null 2>&1 || { echo "ERROR: python3 not found"; exit 1; }
	@command -v go       >/dev/null 2>&1 || { echo "ERROR: go not found";      exit 1; }
	@command -v cargo    >/dev/null 2>&1 || { echo "ERROR: cargo not found";   exit 1; }
	@command -v node     >/dev/null 2>&1 || { echo "ERROR: node not found";    exit 1; }
	@command -v dotnet   >/dev/null 2>&1 || { echo "ERROR: dotnet not found";  exit 1; }
	@echo "All required tools found."

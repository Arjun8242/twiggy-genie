from fastapi import FastAPI

app = FastAPI(title="Twiggy Genie", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    """Process liveness."""
    return {"status": "ok"}

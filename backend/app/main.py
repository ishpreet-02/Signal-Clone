from fastapi import FastAPI

app = FastAPI(
    title="Signal Clone API",
    description="Backend API for the Signal Clone messaging platform.",
    version="0.1.0",
)


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "healthy"}

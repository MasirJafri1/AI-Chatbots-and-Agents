import os


def get_groq_api_key():
    """Return the configured Groq API key.

    Raises ValueError when the key is missing or blank, so the app can
    show a helpful setup message instead of crashing.
    """
    key = os.getenv("GROQ_API_KEY")
    if not key or not key.strip():
        raise ValueError(
            "GROQ_API_KEY is missing. Copy .env.example to .env "
            "and set GROQ_API_KEY=your_groq_api_key_here."
        )
    return key.strip()
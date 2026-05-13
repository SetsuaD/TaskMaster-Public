"""
ollama_manager.py — Ollama API Interface
Manages communication with the local Ollama instance running on the agent node.
Handles model listing, pulling, health checks, and inference execution.

The Ollama URL is configurable via the OLLAMA_URL environment variable.
"""

import os
import time
import logging
import requests

logger = logging.getLogger("taskmaster.ollama")

# ── Ollama API base URL (configurable via environment) ──────────
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")


def check_ollama_status(retries: int = 1, delay: float = 2.0) -> bool:
    """
    Check if the local Ollama server is running and responsive.
    Supports retry logic for startup scenarios where Ollama may
    still be initializing.
    """
    for attempt in range(retries):
        try:
            response = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3)
            if response.status_code == 200:
                return True
        except requests.exceptions.RequestException:
            pass

        if attempt < retries - 1:
            logger.info(f"Ollama not ready, retrying in {delay}s... (attempt {attempt + 1}/{retries})")
            time.sleep(delay)

    return False


def get_installed_models() -> list:
    """
    Get the list of models currently installed in the local Ollama instance.
    Returns a list of model name strings (e.g., ['llama3:latest', 'mistral:latest']).
    """
    try:
        response = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        if response.status_code == 200:
            models = response.json().get("models", [])
            return [model["name"] for model in models]
        return []
    except requests.exceptions.RequestException as error:
        logger.debug(f"Could not query Ollama models: {error}")
        return []


def pull_model(model_name: str) -> bool:
    """
    Instructs the local Ollama to pull (download) a model if not already present.
    This can take a significant amount of time for large models.
    Returns True on success, False on failure.
    """
    # Check if model is already installed
    installed = get_installed_models()
    if model_name in installed:
        logger.info(f"Model '{model_name}' already installed — skipping pull")
        return True

    logger.info(f"Pulling model '{model_name}' from Ollama registry...")

    try:
        response = requests.post(
            f"{OLLAMA_URL}/api/pull",
            json={"name": model_name},
            stream=True,
            timeout=600  # 10 minute timeout for large model downloads
        )

        if response.status_code == 200:
            # Stream the download progress (Ollama sends line-delimited JSON)
            for line in response.iter_lines():
                if line:
                    # Could parse and report progress here in future
                    pass
            logger.info(f"Successfully pulled model '{model_name}'")
            return True
        else:
            logger.error(f"Failed to pull '{model_name}': {response.status_code} {response.text}")
            return False

    except requests.exceptions.RequestException as error:
        logger.error(f"Error pulling model '{model_name}': {error}")
        return False


def run_chat(model_name: str, messages: list, options: dict = None) -> str:
    """
    Executes a multi-turn chat conversation through the local Ollama API.
    This uses /api/chat which accepts a full messages array (system, user,
    assistant roles) for context-aware inference — required by applications
    like the Discord DnD bot that build complex system prompts with history.

    Args:
        model_name: Which Ollama model to use (e.g., 'gemma4:26b')
        messages:   List of message dicts with 'role' and 'content' keys
        options:    Optional Ollama parameters (num_ctx, temperature, etc.)

    Returns:
        The model's response text, or an error message string.

    Connected to:
        - agent.py execute_task() when template is 'ollama_chat'
    """
    request_body = {
        "model": model_name,
        "messages": messages,
        "stream": False,
    }

    # Merge any custom Ollama options (context size, temperature, etc.)
    if options:
        request_body["options"] = options

    try:
        response = requests.post(
            f"{OLLAMA_URL}/api/chat",
            json=request_body,
            timeout=180  # 3 minute timeout for complex chat inference
        )

        if response.status_code == 200:
            result = response.json()
            return result.get("message", {}).get("content", "")
        else:
            error_message = f"Ollama chat error: {response.status_code} {response.text}"
            logger.error(error_message)
            return error_message

    except requests.exceptions.Timeout:
        error_message = f"Chat inference timed out after 180s for model '{model_name}'"
        logger.error(error_message)
        return error_message
    except Exception as error:
        error_message = str(error)
        logger.error(f"Chat inference error: {error_message}")
        return error_message


def run_skill(model_name: str, prompt: str, options: dict = None) -> str:
    """
    Executes a completion/generation through the local Ollama API.
    This is the core inference function that TaskMaster tasks invoke.

    Args:
        model_name: Which Ollama model to use (e.g., 'llama3')
        prompt:     The text prompt to send to the model
        options:    Optional Ollama parameters (num_ctx, temperature, etc.)

    Returns:
        The model's response text, or an error message string.
    """
    request_body = {
        "model": model_name,
        "prompt": prompt,
        "stream": False,
    }

    # Merge any custom Ollama options (context size, temperature, etc.)
    if options:
        request_body["options"] = options

    try:
        response = requests.post(
            f"{OLLAMA_URL}/api/generate",
            json=request_body,
            timeout=120  # 2 minute timeout for inference
        )

        if response.status_code == 200:
            result = response.json()
            return result.get("response", "")
        else:
            error_message = f"Ollama error: {response.status_code} {response.text}"
            logger.error(error_message)
            return error_message

    except requests.exceptions.Timeout:
        error_message = f"Inference timed out after 120s for model '{model_name}'"
        logger.error(error_message)
        return error_message
    except Exception as error:
        error_message = str(error)
        logger.error(f"Inference error: {error_message}")
        return error_message

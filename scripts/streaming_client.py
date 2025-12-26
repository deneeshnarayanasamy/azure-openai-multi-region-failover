"""
Azure OpenAI Streaming Client with Retry Logic

Client-side retry strategy for streaming (SSE) requests where APIM-level 
failover isn't possible due to the unbuffered nature of streaming responses.

Usage:
    from streaming_client import stream_with_retry, create_client
    
    client = create_client(
        endpoint="https://your-afd.azurefd.net",
        api_key="your-apim-key"
    )
    
    for token in stream_with_retry(client, [
        {"role": "user", "content": "Explain quantum computing"}
    ]):
        print(token, end="", flush=True)
"""

import os
import time
from typing import Generator, List, Dict, Any, Optional
from openai import AzureOpenAI, RateLimitError, APIError, APIConnectionError


def create_client(
    endpoint: Optional[str] = None,
    api_key: Optional[str] = None,
    api_version: str = "2024-08-01-preview"
) -> AzureOpenAI:
    """
    Create an Azure OpenAI client.
    
    Args:
        endpoint: Azure OpenAI or AFD endpoint URL
        api_key: API key (Azure OpenAI key or APIM subscription key)
        api_version: API version to use
        
    Returns:
        Configured AzureOpenAI client
    """
    return AzureOpenAI(
        azure_endpoint=endpoint or os.getenv("AZURE_OPENAI_ENDPOINT"),
        api_key=api_key or os.getenv("AZURE_OPENAI_API_KEY"),
        api_version=api_version
    )


def stream_with_retry(
    client: AzureOpenAI,
    messages: List[Dict[str, str]],
    model: str = "gpt-4o",
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_tokens: int = 4096,
    temperature: float = 0.7,
    timeout: float = 30.0
) -> Generator[str, None, None]:
    """
    Stream chat completions with exponential backoff retry logic.
    
    Since APIM cannot failover mid-stream for SSE responses, this client-side
    retry logic handles rate limits and transient errors by restarting the
    entire request with exponential backoff.
    
    Args:
        client: AzureOpenAI client instance
        messages: List of message dicts with 'role' and 'content'
        model: Model deployment name
        max_retries: Maximum number of retry attempts
        base_delay: Base delay in seconds for exponential backoff
        max_tokens: Maximum tokens in response
        temperature: Sampling temperature
        timeout: Request timeout in seconds
        
    Yields:
        Token strings as they arrive from the stream
        
    Raises:
        RateLimitError: If all retries exhausted due to rate limiting
        APIError: If all retries exhausted due to API errors
        Exception: For other unrecoverable errors
    """
    last_exception = None
    
    for attempt in range(max_retries):
        try:
            stream = client.chat.completions.create(
                model=model,
                messages=messages,
                stream=True,
                max_tokens=max_tokens,
                temperature=temperature,
                timeout=timeout
            )
            
            for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
            
            # Stream completed successfully
            return
            
        except RateLimitError as e:
            last_exception = e
            if attempt < max_retries - 1:
                wait_time = (2 ** attempt) * base_delay
                print(f"\n[Rate limited, retrying in {wait_time}s... (attempt {attempt + 1}/{max_retries})]")
                time.sleep(wait_time)
                continue
            raise
            
        except APIConnectionError as e:
            last_exception = e
            if attempt < max_retries - 1:
                wait_time = (2 ** attempt) * base_delay
                print(f"\n[Connection error, retrying in {wait_time}s... (attempt {attempt + 1}/{max_retries})]")
                time.sleep(wait_time)
                continue
            raise
            
        except APIError as e:
            last_exception = e
            # Only retry on 5xx errors
            if hasattr(e, 'status_code') and e.status_code >= 500:
                if attempt < max_retries - 1:
                    wait_time = (2 ** attempt) * base_delay
                    print(f"\n[Server error {e.status_code}, retrying in {wait_time}s... (attempt {attempt + 1}/{max_retries})]")
                    time.sleep(wait_time)
                    continue
            raise
            
        except Exception as e:
            last_exception = e
            # For unexpected errors, still retry with backoff
            if attempt < max_retries - 1:
                wait_time = (2 ** attempt) * base_delay
                print(f"\n[Unexpected error: {type(e).__name__}, retrying in {wait_time}s... (attempt {attempt + 1}/{max_retries})]")
                time.sleep(wait_time)
                continue
            raise
    
    # Should not reach here, but just in case
    if last_exception:
        raise last_exception


def stream_with_callback(
    client: AzureOpenAI,
    messages: List[Dict[str, str]],
    on_token: callable,
    on_complete: Optional[callable] = None,
    on_error: Optional[callable] = None,
    **kwargs
) -> None:
    """
    Stream with callback functions for token handling.
    
    Args:
        client: AzureOpenAI client instance
        messages: List of message dicts
        on_token: Callback function called for each token (receives str)
        on_complete: Optional callback when stream completes
        on_error: Optional callback on error (receives Exception)
        **kwargs: Additional arguments passed to stream_with_retry
    """
    try:
        for token in stream_with_retry(client, messages, **kwargs):
            on_token(token)
        
        if on_complete:
            on_complete()
            
    except Exception as e:
        if on_error:
            on_error(e)
        else:
            raise


# Example usage
if __name__ == "__main__":
    # Configuration - update these values
    ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT", "https://your-afd.azurefd.net")
    API_KEY = os.getenv("AZURE_OPENAI_API_KEY", "your-api-key")
    MODEL = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")
    
    print("=" * 60)
    print("Azure OpenAI Streaming Client with Retry Logic")
    print("=" * 60)
    
    # Create client
    client = create_client(endpoint=ENDPOINT, api_key=API_KEY)
    
    # Example conversation
    messages = [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Explain the concept of multi-region failover in cloud computing in 3 sentences."}
    ]
    
    print("\nStreaming response:\n")
    print("-" * 40)
    
    # Stream with retry
    full_response = ""
    for token in stream_with_retry(client, messages, model=MODEL):
        print(token, end="", flush=True)
        full_response += token
    
    print("\n" + "-" * 40)
    print(f"\nTotal response length: {len(full_response)} characters")
    print("=" * 60)

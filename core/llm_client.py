import os
from openai import OpenAI
from dotenv import load_dotenv
load_dotenv()
DATABRICKS_TOKEN = os.getenv("DATABRICKS_TOKEN")
BASE_URL = os.getenv("BASE_URL")
MODEL = os.getenv("MODEL")

# initialize the Databricks‐flavored client
client = OpenAI(api_key=DATABRICKS_TOKEN, base_url=BASE_URL)

def ask_llm(prompt: str, system: str = "You are a helpful assistant.",  max_tokens = 400, temperature=0.4, response_format=None) -> str:
    """
    Wraps the Databricks OpenAI chat endpoint.
    """
    kwargs = {
        "model": MODEL,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt}
        ],
        "max_tokens": max_tokens,
    }
    if response_format is not None:
        kwargs["response_format"] = response_format
    response = client.chat.completions.create(**kwargs)
    return response.choices[0].message.content.strip()

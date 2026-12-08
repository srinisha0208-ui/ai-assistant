"""Terminal chatbot using the Google GenAI SDK and Gemini 2.5 Flash."""

import os
from dotenv import load_dotenv
from google import genai
from google.genai import types

# Load environment variables from the .env file into the current environment
load_dotenv()

# Retrieve the Gemini API key from the loaded environment variables
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    raise ValueError("GEMINI_API_KEY was not found. Please set it in your .env file.")

# Initialize the Google GenAI client with the API key
client = genai.Client(api_key=api_key)

# Create a multi-turn chat session with the specified model and system instruction
chat = client.chats.create(
    model="gemini-3.5-flash-lite",
    config=types.GenerateContentConfig(
        system_instruction=(
            "You are a helpful assistant that helps users solve problems "
            "and answer questions clearly."
        )
    ),
)


def main() -> None:
    """Run the interactive terminal chat loop."""
    print("Gemini Chatbot ready. Type 'exit' to quit.\n")

    # Continuously prompt the user for input until they type 'exit'
    while True:
        user_input = input("You: ")

        # Stop the chatbot if the user types 'exit'
        if user_input.strip().lower() == "exit":
            print("Goodbye!")
            break

        # Skip empty submissions so we don't send blank messages to the API
        if not user_input.strip():
            continue

        # Send the user's message to the chat session and print the model's reply
        response = chat.send_message(user_input)
        print(f"\nAssistant: {response.text}\n")


if __name__ == "__main__":
    main()

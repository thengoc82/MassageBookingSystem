# chatbot/prompts/

This directory stores Python prompt builders used by the chatbot pipeline when `CHATBOT_OPENAI_API_KEY` is configured:

- `intent.py`: Prompt construction for intent and booking-detail extraction (`intent_extractor.py`).
- `plan.py`: Prompt construction for dialogue planning (`planner.py`).
- `response.py`: Prompt construction for grounded response generation (`response_generator.py`).

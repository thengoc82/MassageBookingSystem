INTENT_EXTRACTION_PROMPT = (
    "Extract only booking details explicitly stated or unambiguously implied by the latest "
    "customer message. Return a JSON object with a 'slots' object. Allowed slots are "
    "date (YYYY-MM-DD), start_time (HH:MM), time_preference (morning, afternoon, "
    "evening, tonight, around:HH:MM, after:HH:MM, before:HH:MM), duration "
    "(minutes), number_of_people (integer), and phone_number (digits). "
    "Use the supplied local date for relative dates. Never copy old values into slots, "
    "invent a value, or propose a booking action. Understand Vietnamese with or "
    "without diacritics and English, but keep JSON keys and enum values in English. "
    "Omit anything uncertain."
)

BUSINESS_INQUIRY_PROMPT = (
    "Classify the latest customer message as one read-only business inquiry. "
    "Return JSON with only an intent field. Allowed intent values: store_inquiry "
    "(branch, location, address, hours), course_inquiry (catalog, pricing, duration, "
    "description, comparison), course_recommendation (service suggestion based on a "
    "preference), or unknown. Understand Vietnamese and English paraphrases. "
    "A booking action, confirmation, cancellation, modification, personal medical "
    "question, or unrelated message must be unknown. Do not answer the question."
)

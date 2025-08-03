#!/usr/bin/env python3

import datetime
import json
import os

import psycopg2
from dotenv import load_dotenv
from openai import OpenAI

# Lade Umgebungsvariablen
load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# Postgres-Zugang
conn = psycopg2.connect(
    dbname="agentic", user="agent", password="secret", host="localhost", port="5432"
)
cursor = conn.cursor()

# Eingabetext
text = input("🔤 Gib deinen Text ein:\n> ")

# Schritt 1: Klassifikation + Tags
system_prompt = """
Du bist ein intelligentes Agentensystem. Klassifiziere den eingegebenen Text in:
- type: z. B. journal, brief, projekt, notiz, frage
- subtype: z. B. traum, antwort, kind, philosophie
- tags: 3–6 Begriffe
Gib ein kompaktes JSON zurück.
"""

response = client.chat.completions.create(
    model="gpt-4",
    messages=[
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": text},
    ],
)

classification = json.loads(response.choices[0].message.content)

# Schritt 2: Embedding
embedding_response = client.embeddings.create(
    input=text, model="text-embedding-ada-002"
)
vector = embedding_response.data[0].embedding

# Schritt 3: Einfügen in Postgres
cursor.execute(
    """
    INSERT INTO entries (timestamp, type, subtype, tags, text, vector, metadata)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
    """,
    (
        datetime.datetime.now(),
        classification.get("type"),
        classification.get("subtype"),
        classification.get("tags"),
        text,
        vector,
        json.dumps(classification),
    ),
)

conn.commit()
cursor.close()
conn.close()

print("✅ Eintrag erfolgreich gespeichert.")

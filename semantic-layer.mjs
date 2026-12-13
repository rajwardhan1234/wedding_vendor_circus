/**
 * Semantic Embedding Layer (BAAI/bge-small-en-v1.5 via Ollama)
 * Resolves synonyms (pax/plates/ladies/log -> guest_count, UPI/advance/₹ -> payment_amount)
 * and outputs strict JSON before Legislature.
 */

const OLLAMA_EMBED_URL = process.env.OLLAMA_EMBED_URL || "http://localhost:11434/api/embeddings";
const EMBED_MODEL = process.env.EMBED_MODEL || "qllama/bge-small-en-v1.5";

const ANCHORS = {
  guest_count: "guest count pax plates ladies people log aadmi mehman attendees headcount",
  payment_amount: "paid advance UPI transfer rupees ₹ payment receipt transaction diya bheja",
  vendor_quote: "quote rate per plate thali package price estimate cost total bill kharcha kitna banega",
  event_date: "wedding date muhurat timing schedule shift postponed tarikh",
  deadline: "deadline last date hold expires tomorrow reply soon",
  booking_status: "confirmed booking pending cancelled final approved",
  room_count: "rooms kamre hotel accommodation stay",
};

let anchorVectors = null;

async function getEmbedding(text) {
  const res = await fetch(OLLAMA_EMBED_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model: EMBED_MODEL, prompt: text }),
  });
  if (!res.ok) throw new Error(`Embedding error: ${res.status}`);
  const data = await res.json();
  return data.embedding;
}

function cosineSim(a, b) {
  let dot = 0, na = 0, nb = 0;
  for (let i = 0; i < a.length; i++) {
    dot += a[i] * b[i];
    na += a[i] * a[i];
    nb += b[i] * b[i];
  }
  return dot / (Math.sqrt(na) * Math.sqrt(nb) + 1e-9);
}

export async function semanticClassify(text) {
  // Deterministic guard: never mix up currency vs headcount
  const lower = text.toLowerCase();
  const hasCurrency = /₹|rs\.?|inr|upi|advance|adv\s*given|paid|diye|diya|bheje/.test(lower);
  const hasHeadcountWord = /\b(pax|guests?|plates?|ladies|people|log|aadmi|headcount)\b/.test(lower);
  const hasRoomWord = /\b(rooms?|accommodation|hotel)\b/.test(lower);

  if (!anchorVectors) {
    anchorVectors = {};
    for (const [k, v] of Object.entries(ANCHORS)) {
      anchorVectors[k] = await getEmbedding(v);
    }
  }

  const vec = await getEmbedding(text);
  let bestAttr = "booking_status";
  let bestScore = -1;
  for (const [attr, avec] of Object.entries(anchorVectors)) {
    const score = cosineSim(vec, avec);
    if (score > bestScore) {
      bestScore = score;
      bestAttr = attr;
    }
  }

  if (hasCurrency && bestAttr === "guest_count") bestAttr = "payment_amount";
  if (hasHeadcountWord && !hasCurrency) bestAttr = "guest_count";
  if (hasRoomWord && !hasCurrency && /\d/.test(lower)) bestAttr = "room_count";

  return {
    semanticAttribute: bestAttr,
    confidence: Number(bestScore.toFixed(3)),
    hasCurrency,
    hasHeadcountWord,
  };
}

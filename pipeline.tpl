module demo.video
app "ProductVideo" via local on compute

connector image-io = polyglot.connector@1 (
  connection = "media-host",
  timeoutMs = 18000
)

connector script-llm = llm.query@1 (
  protocol = "ollama",
  baseUri = "http://127.0.0.1:11434",
  model = "gemma4:12b-it-qat",
  timeoutMs = 120000,
  apiKeySecret = "llm-api-key",
  temperature = 0,
  maxTokens = 650,
  promptPath = "product",
  carryFields = (prepared = "."),
  systemPrompt = "Write a 3-beat script for a short vertical product video using only the supplied JSON data.\n\nRules:\n1. Output strictly valid JSON matching the schema below.\n2. Generate 3 beats corresponding to the 3 frames:\n   - Beat 1 (Hook): A punchy 1-sentence hook (around 5–8 words). Do not state the brand or product name, as they are already on screen.\n   - Beat 2 (Specs): Explain the practical benefits of the first three specs in order (around 15–20 words). Focus on what they do for the user rather than just reading the spec names.\n   - Beat 3 (CTA): One short closing sentence (around 6–10 words) stating the current price in spoken currency (\"129 euros\") and a simple call to action.\n3. Keep \"caption\" to a short 2–4 word on-screen overlay summarizing that beat.\n4. Every \"narration\" string must be natural spoken English and end with punctuation."
)

connector speech-io = polyglot.connector@1 (
  connection = "speech-host",
  timeoutMs = 75000
)

connector video-io = polyglot.connector@1 (
  connection = "media-host",
  timeoutMs = 110000
)

record VideoRequest
  jobId: string
  productJson: string

record ProductDetails
  jobId: string
  title: string
  brand: string
  price: string
  badge: string
  rating: string
  specs: list<string>
  frames: list<Frame>
  affiliateUrl: string

record Frame
  label: string
  imageUrl: string

record FetchedProduct
  product: ProductDetails
  images: list<string>

record PreparedProduct
  product: ProductDetails
  slides: list<string>

record ScriptBeat
  narration: string
  caption: string

record ScriptedProduct
  prepared: PreparedProduct
  beats: list<ScriptBeat>

record TimedBeat
  narration: string
  caption: string
  startMs: int32
  endMs: int32

record VoicedProduct
  prepared: PreparedProduct
  audio: string
  beats: list<TimedBeat>

record VideoResult
  jobId: string
  status: string
  video: string
  affiliateUrl: string
  warning: string

pipeline of VideoResult: main
  ingest VideoRequest
    as "Ingest And Validate Product"
  query ProductDetails using image-io.images.fetch@1
    as "Fetch Product Images"
  command FetchedProduct using video-io.artwork.prepare@1
    as "Prepare Product Artwork"
  query PreparedProduct using script-llm.decide@1
    as "Generate Short Script"
  validate ScriptedProduct
    as "Validate Short Script"
  command ScriptedProduct using speech-io.voiceover.synthesize@1
    as "Synthesize Voiceover"
  command VoicedProduct using video-io.video.compose@1
    as "Compose Vertical Video"

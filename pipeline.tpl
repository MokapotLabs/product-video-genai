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
  timeoutMs = 45000,
  apiKeySecret = "llm-api-key",
  temperature = 0,
  maxTokens = 650,
  promptPath = "product",
  carryFields = (prepared = "."),
  systemPrompt = "Write natural spoken English for a short product video. Use exactly three beats: a hook (max 8 narrated words), the benefits of the first three specs in their supplied order (max 21 words), and a complete closing sentence with the price in spoken currency and a simple call to action (max 10 words). Each beat must stand on its own and end with punctuation. The visuals already show the brand, title, first three specs, price and discount. Use only supplied facts. Each caption is one short line. Return the specified JSON."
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

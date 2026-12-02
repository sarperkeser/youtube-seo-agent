import re
import time
from google import genai
from google.genai import types
from google.genai.errors import ClientError
from schemas import FinalMetadataPackage, SceneAnalysis, VideoChapter

PREFERRED_MODELS = [
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "gemini-3.1-flash-preview",
    "gemini-2.5-flash-lite",
    "gemini-3.1-pro-preview",
    "gemini-2.5-pro",
]


def get_available_models(client: genai.Client) -> list[str]:
  """API anahtarında generateContent destekleyen modelleri öncelik sırasına göre döndürür."""
  available = []
  for m in client.models.list():
    name = (m.name or "").replace("models/", "")
    actions = (
        getattr(m, "supported_actions", None)
        or getattr(m, "supported_generation_methods", None)
        or []
    )
    if "generateContent" in actions and "gemini" in name:
      available.append(name)

  ordered = [m for m in PREFERRED_MODELS if m in available]
  for m in available:
    if m not in ordered:
      ordered.append(m)

  return ordered or ["gemini-3-flash-preview", "gemini-2.5-flash"]


def _is_rate_limit_error(err: Exception) -> bool:
  msg = str(err)
  return (
      "429" in msg
      or "RESOURCE_EXHAUSTED" in msg
      or "quota" in msg.lower()
      or "rate" in msg.lower()
  )


def _generate_with_resilience(
    client: genai.Client,
    models: list[str],
    contents,
    config: types.GenerateContentConfig,
    allow_search_fallback: bool = False,
):
  """429 kota hatalarında bekleme, arama aracını kapatma ve yedek modele geçme stratejisi uygular."""
  last_error = None

  for idx, model_id in enumerate(models):
    try:
      return client.models.generate_content(
          model=model_id,
          contents=contents,
          config=config,
      )
    except ClientError as e:
      last_error = e
      if not _is_rate_limit_error(e):
        raise

      # 1. Google Search aracı açıkken 429 alındıysa önce aramasız dene
      if allow_search_fallback and getattr(config, "tools", None):
        print(
            f"   [Uyarı] {model_id} üzerinde arama kotası aşıldı; 15 sn"
            " beklenip arama aracı olmadan deneniyor..."
        )
        time.sleep(15)
        try:
          no_search_config = types.GenerateContentConfig(
              temperature=config.temperature,
              response_mime_type=config.response_mime_type,
              response_schema=config.response_schema,
          )
          return client.models.generate_content(
              model=model_id,
              contents=contents,
              config=no_search_config,
          )
        except ClientError as e2:
          last_error = e2
          if not _is_rate_limit_error(e2):
            raise

      # 2. Dakikalık token (TPM) sıfırlanması için bekle ve aynı modeli bir kez daha dene
      print(
          f"   [Uyarı] {model_id} kota sınırına ulaştı. 25 sn bekleniyor..."
      )
      time.sleep(25)
      try:
        retry_config = (
            types.GenerateContentConfig(
                temperature=config.temperature,
                response_mime_type=config.response_mime_type,
                response_schema=config.response_schema,
            )
            if allow_search_fallback
            else config
        )
        return client.models.generate_content(
            model=model_id,
            contents=contents,
            config=retry_config,
        )
      except ClientError as e3:
        last_error = e3
        if not _is_rate_limit_error(e3):
          raise
        if idx + 1 < len(models):
          print(
              f"   [Bilgi] {model_id} günlük kotası dolu görünüyor -> Yedek"
              f" modele geçiliyor: {models[idx + 1]}"
          )

  raise last_error


def _shift_timestamp(ts: str, offset_seconds: int) -> str:
  """Parça içi zaman damgasına (örn: 04:15) başlangıç ofsetini ekler."""
  match = re.search(r"(?:(\d+):)?(\d{1,2}):(\d{2})", ts)
  if not match:
    return ts

  h = int(match.group(1) or 0)
  m = int(match.group(2))
  s = int(match.group(3))

  total = h * 3600 + m * 60 + s + offset_seconds
  new_h = total // 3600
  new_m = (total % 3600) // 60
  new_s = total % 60

  if new_h > 0:
    return f"{new_h}:{new_m:02d}:{new_s:02d}"
  return f"{new_m:02d}:{new_s:02d}"


class VideoAnalystAgent:
  """Videoyu (veya parçalarını) izleyip sesli yorumları dinleyerek olay günlüğü çıkarır."""

  def __init__(self, client: genai.Client, models: list[str]):
    self.client = client
    self.models = models

  def analyze_chunk(
      self,
      uploaded_file,
      game_name: str,
      episode_number: int,
      part_index: int = 1,
      total_parts: int = 1,
      offset_seconds: int = 0,
  ) -> SceneAnalysis:
    prompt = f"""
        Oyun: {game_name} | Bölüm: {episode_number} (Video Parçası: {part_index}/{total_parts})
        Bu oynanış videosunu başından sonuna kadar izle ve oyuncunun Türkçe sesli yorumlarını dinle.
        1. Bu kısımda neler olduğunu kronolojik olarak özetle.
        2. Kritik hikaye seçimlerini, boss/zorlu savaşları, alınan görevleri ve oyuncunun komik/ilginç tepkilerini listele.
        3. Ekranda görünen veya sesli geçen tüm özel isimleri (karakter, gezegen, fraksiyon, yetenek, görev adları) not et.
        4. 00:00'dan başlayarak bu video dosyasındaki önemli sahne geçişlerinin kesin zaman damgalarını (Chapters) çıkar.
        """

    try:
      tok = self.client.models.count_tokens(
          model=self.models[0], contents=[uploaded_file, prompt]
      )
      print(
          f"[2/4 VideoAnalyst] Parça {part_index}/{total_parts} analiz"
          f" ediliyor (~{tok.total_tokens:,} token)..."
      )
    except Exception:
      print(
          f"[2/4 VideoAnalyst] Parça {part_index}/{total_parts} analiz"
          " ediliyor..."
      )

    response = _generate_with_resilience(
        client=self.client,
        models=self.models,
        contents=[uploaded_file, prompt],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=SceneAnalysis,
            temperature=0.2,
        ),
    )

    chunk_analysis = SceneAnalysis.model_validate_json(response.text)

    if offset_seconds > 0:
      chunk_analysis.chapters = [
          VideoChapter(
              timestamp=_shift_timestamp(c.timestamp, offset_seconds),
              title=c.title,
          )
          for c in chunk_analysis.chapters
      ]

    return chunk_analysis

  @staticmethod
  def merge_analyses(analyses: list[SceneAnalysis]) -> SceneAnalysis:
    if len(analyses) == 1:
      return analyses[0]

    combined_summary = "\n\n".join(
        [f"Bölüm Kısmı {i+1}: {a.game_summary}" for i, a in enumerate(analyses)]
    )
    combined_moments = []
    combined_terms = []
    combined_chapters = []
    seen_terms = set()

    for a in analyses:
      combined_moments.extend(a.key_moments)
      combined_chapters.extend(a.chapters)
      for term in a.detected_lore_terms:
        if term.lower() not in seen_terms:
          seen_terms.add(term.lower())
          combined_terms.append(term)

    return SceneAnalysis(
        game_summary=combined_summary,
        key_moments=combined_moments,
        detected_lore_terms=combined_terms,
        chapters=combined_chapters,
    )


class LoreAndTagAgent:
  """Oyun terimlerini doğrular ve geniş SEO etiket havuzu oluşturur."""

  def __init__(self, client: genai.Client, models: list[str]):
    self.client = client
    self.models = models

  def run(
      self, analysis: SceneAnalysis, game_name: str, episode_number: int
  ) -> str:
    print(
        "[3/4 LoreAndTag] Oyun terimleri doğrulanıyor ve etiket havuzu"
        " çıkarılıyor..."
    )
    prompt = f"""
        Oyun: {game_name} (Bölüm {episode_number})
        Videodan çıkarılan ham terimler: {', '.join(analysis.detected_lore_terms)}
        Bölüm özeti: {analysis.game_summary}

        Görevler:
        1. Bu oyundaki özel isimlerin (karakter, mekan, görev, fraksiyon) resmi ve doğru yazılışlarını doğrula, düzeltilmiş listeyi ver.
        2. YouTube SEO için bu videoya yazılabilecek TÜM etiketleri (geniş oyun etiketleri, Türkçe oynanış/walkthrough etiketleri, bölüm numarası kombinasyonları, videoda geçen boss/görev/karakter isimleri ve İngilizce karşılıkları) üret.
        """

    response = _generate_with_resilience(
        client=self.client,
        models=self.models,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.3,
        ),
        allow_search_fallback=True,
    )
    return response.text


class CopywriterAgent:
  """Kanal üslubuna uygun 5 farklı başlık, 5 farklı açıklama ve tüm etiketleri derler."""

  def __init__(self, client: genai.Client, models: list[str]):
    self.client = client
    self.models = models

  def run(
      self,
      analysis: SceneAnalysis,
      verified_lore_and_tags: str,
      game_name: str,
      episode_number: int,
      channel_name: str = "Game and Chill",
  ) -> FinalMetadataPackage:
    print(
        "[4/4 Copywriter] 5 başlık, 5 açıklama ve tam etiket listesi"
        " yazılıyor..."
    )
    chapters_text = "\n".join(
        [f"{c.timestamp} - {c.title}" for c in analysis.chapters]
    )

    prompt = f"""
        Sen '{channel_name}' adlı Türkçe YouTube oyun kanalının içerik stratejistisin.
        Aşağıdaki doğrulanmış analiz verilerini kullanarak eksiksiz bir YouTube yayın paketi hazırla.

        Oyun: {game_name}
        Bölüm: {episode_number}
        Doğrulanmış Olay Özeti: {analysis.game_summary}
        Öne Çıkan Anlar: {analysis.key_moments}
        Zaman Damgaları:
        {chapters_text}

        Doğrulanmış Terimler ve Etiket Araştırması:
        {verified_lore_and_tags}

        ÜRETİM KURALLARI:
        1. **5 Farklı Başlık Örneği (`titles`):**
           Her biri farklı bir izleyici kitlesini hedefleyen 5 benzersiz başlık yaz:
           - 1. Başlık: Hikaye ve Kritik Seçim Odaklı
           - 2. Başlık: Aksiyon, Savaş ve Zorluk Odaklı
           - 3. Başlık: Merak Uyandıran / Gizem Odaklı (abartılı clickbait olmadan)
           - 4. Başlık: Klasik Walkthrough / Rehber SEO Odaklı
           - 5. Başlık: Kısa, Vurucu ve Doğrudan Olay Odaklı
           (Her başlıkta oyun adı ve Bölüm {episode_number} bilgisi yer alsın.)

        2. **5 Farklı Açıklama Örneği (`descriptions`):**
           Her biri farklı giriş kancasına ve üsluba sahip 5 tam açıklama metni yaz:
           - 1. Açıklama: Hikaye ve Evren Atmosferi Odaklı
           - 2. Açıklama: Aksiyon ve Bölümdeki Kritik Kırılma Anları Odaklı
           - 3. Açıklama: YouTube & Google Arama Motoru (SEO) Odaklı
           - 4. Açıklama: Samimi Sohbet ve 'Game and Chill' Muhabbeti Odaklı
           - 5. Açıklama: Kısa, Öz ve Mobil Okumaya Uygun Format
           *Zorunlu:* Her 5 açıklamanın altına yukarıdaki zaman damgalarını (`00:00 - ...`) eksiksiz ekle ve sonunda abone olma/beğeni çağrısı ile ilgili hashtag'lere (#{game_name.replace(' ', '')} #TürkçeOynanış) yer ver.

        3. **Yazılabilecek Tüm Etiketler (`all_tags`):**
           Hem Türkçe hem İngilizce olmak üzere bu video için kullanılabilecek tüm alakalı etiketleri (en önemliden en genele doğru sıralı, 40-50 adet) liste olarak döndür.
        """

    response = _generate_with_resilience(
        client=self.client,
        models=self.models,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=FinalMetadataPackage,
            temperature=0.6,
        ),
    )
    return FinalMetadataPackage.model_validate_json(response.text)
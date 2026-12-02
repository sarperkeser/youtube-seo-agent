from pydantic import BaseModel, Field


class VideoChapter(BaseModel):
  timestamp: str = Field(
      description="Zaman damgası (örn: 00:00, 14:25 veya 1:05:10)"
  )
  title: str = Field(description="Kısa, açıklayıcı Türkçe bölüm başlığı")


class SceneAnalysis(BaseModel):
  game_summary: str = Field(description="Bölümde yaşanan olayların genel özeti")
  key_moments: list[str] = Field(
      description="Kritik seçimler, boss savaşları ve komik/ilginç yorum anları"
  )
  detected_lore_terms: list[str] = Field(
      description="Ekranda görülen veya sesli söylenen özel isimler, görevler, karakterler"
  )
  chapters: list[VideoChapter] = Field(
      description="00:00 ile başlayan kronolojik zaman damgaları"
  )


class TitleOption(BaseModel):
  angle: str = Field(
      description="Başlık stratejisi (örn: Hikaye/Seçim Odaklı, Aksiyon/Boss Odaklı, Merak Uyandıran, Klasik SEO, Kısa & Vurucu)"
  )
  title: str = Field(description="YouTube video başlığı")


class DescriptionOption(BaseModel):
  style: str = Field(
      description="Açıklama tarzı (örn: Hikaye & Atmosfer, Aksiyon & Öne Çıkanlar, SEO Yoğun, Samimi Sohbet, Kısa & Öz)"
  )
  body: str = Field(
      description="Zaman damgaları ve kanal çağrısı dahil tam açıklama metni"
  )


class FinalMetadataPackage(BaseModel):
  titles: list[TitleOption] = Field(
      description="Tam olarak 5 farklı başlık örneği"
  )
  descriptions: list[DescriptionOption] = Field(
      description="Tam olarak 5 farklı açıklama örneği"
  )
  all_tags: list[str] = Field(
      description="Yazılabilecek tüm Türkçe ve İngilizce SEO etiketleri (35-50 adet)"
  )
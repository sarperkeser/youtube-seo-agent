import os
from pathlib import Path
from dotenv import load_dotenv
from google import genai
from google.genai import types
from media_ingestor import prepare_proxy_chunks, upload_to_gemini
from agents import get_available_models, _generate_with_resilience

load_dotenv()

EDITING_ANALYSIS_PROMPT = (
    "Sen üst düzey bir YouTube video kurgucusu, görsel hikaye anlatıcısı ve kurgu otomasyonu mimarısın. \n"
    "Sana verilen anime yorum/inceleme videosunu başından sonuna kadar hem görsel hem işitsel olarak analiz et. Amacın başlık veya açıklama yazmak değil; bu videonun **kurgu stilini (Editing DNA) tersine mühendislikle çözmek**, ileride kurguyu otomatize edebilmek için **kural tabanlı bir şablon çıkarmak** ve kurguyu bir üst seviyeye taşıyacak **gelişim raporu** hazırlamaktır.\n\n"
    "Analizini aşağıdaki 6 ana başlık altında oluştur. ÖNEMLİ KURAL: Videonun sol üst köşesinde o anın gerçek zaman sayacı (`SS:DD:SS`) yazılıdır; tüm zaman damgalarını tahmin etmeden doğrudan sol üst köşedeki bu sayaçtan okuyarak (`DD:SS` formatında) kanıtla:\n\n"
    "### 1. Ritim, Tempo ve Kesme (Cut) Analizi\n"
    "- **Ortalama Sahne Süresi (ASL):** Videoda görüntünün ortalama kaç saniyede bir değiştiğini (hızlı kurgu mu, uzun bloklar mı) değerlendir.\n"
    "- **Kesme Türleri:** Sert kesmeler (Hard Cut), nefes boşluklarının alınması (Jump Cut), sesin görüntüden önce/sonra geldiği geçişler (J-Cut / L-Cut) nerelerde ve nasıl kullanılmış?\n"
    "- **Tempo Değişimleri:** Giriş (ilk 30 saniye), ana argüman bölümleri, mizahi anlar ve kapanış arasında kurgu hızı nasıl değişiyor? Zaman damgalarıyla 3-4 somut örnek ver.\n\n"
    "### 2. Görsel Katmanlar ve B-Roll Kullanım Stratejisi\n"
    "- **Ekran Paylaşımı Oranı:** Konuşmacı (yüz kamerası / PNGTuber / avatar) ile anime klipleri, manga panelleri ve tam ekran görseller arasındaki geçiş dengesi nasıl?\n"
    "- **Dinamik Hareketler (Keyframing):** Statik görsellerde veya konuşmacı kamerasında ani yakınlaştırma (Punch-in Zoom), yavaş yaklaşma (Ken Burns), ekran sallanması veya kaydırma hareketleri hangi duygu durumlarında tetikleniyor?\n"
    "- **Metin, Meme ve Grafik Bindirmeleri (Overlays):** Ekrana gelen yazılar, karakter isim kartları, yeşil ekran/meme kesitleri veya sansür/vurgular ne sıklıkta ve hangi amaçla (bilgi verme, komedi, vurgu) kullanılmış?\n\n"
    "### 3. Ses Tasarımı, Müzik ve Atmosfer Yönetimi\n"
    "- **Arka Plan Müziği (BGM):** Müzik seçimi (anime OST, lo-fi, gerilim vb.) anlatımın tonuna göre nerelerde değişiyor veya tamamen kesiliyor? (Sessizliğin mizah veya ciddiyet için kullanıldığı anları `DD:SS` ile işaretle.)\n"
    "- **Ses Efektleri (SFX):** Geçişlerdeki *whoosh*, vurgu anlarındaki *pop/boom*, komedi anlarındaki anime efekt sesleri nasıl konumlandırılmış?\n"
    "- **Ses Miksajı:** Konuşmacı sesi ile anime sahne sesleri/müzik arasındaki denge (ducking) nasıl yönetilmiş?\n\n"
    '### 4. Kurgu Otomasyonu İçin "Tetikleyici -> Aksiyon" Kuralları (En Kritik Bölüm)\n'
    'Bu kanalın kurgusunu gelecekte yapay zeka veya script ile otomatize edebilmek için videodan çıkardığın **tekrarlanabilir kurgu kalıplarını** `EĞER [Konuşma/Sahne Tetikleyicisi] OLURSA -> [Kurgu Aksiyonu] UYGULA` formatında listele. (En az 8-10 somut kural çıkar; örneğin: *"EĞER konuşmacı bir anime karakterinin adını ilk kez anarsa -> 2 saniyeliğine karakterin manga panelini veya tanıtım sahnesini %105 zoom ile ekrana getir"* gibi.)\n\n'
    "### 5. Kurgusal Güçlü Yönler ve Gelişim / İyileştirme Önerileri\n"
    "- **İzleyiciyi Tutan (Retention) Doğru Hamleler:** Videonun temposunu kurtaran ve izleyiciyi ekranda tutan en başarılı 3 kurgu dokunuşu (zaman damgalarıyla).\n"
    "- **Sıkıcılaşan / Düşen Noktalar:** Görsel değişimin geciktiği, tekrara düşen veya kurgu müdahalesiyle çok daha vurucu hale gelebilecek anlar (`DD:SS` belirterek) ve bunların nasıl düzeltileceği.\n\n"
    '### 6. Kanalın "Kurgu Stili DNA Profili" (Sistem Şablonu)\n'
    'Raporun en sonunda, bu kanalın diğer videolarını da aynı stille kurgulamak veya yeni videoları bu standartla kıyaslamak için kullanılabilecek özet bir **"Kurgu Stil Rehberi (Style Blueprint)"** oluştur (Tempo puanı, kesme sıklığı, görsel yoğunluk, imza geçişler ve kurgu kuralları özeti).'
)


def run_editing_style_report(video_url: str, report_name: str):
    client = genai.Client(
        api_key=os.environ["GEMINI_API_KEY"],
        http_options=types.HttpOptions(api_version="v1beta")
    )
    models = get_available_models(client)
    print(f"[Sistem] Aktif model sırası: {', '.join(models[:3])}")

    chunks = prepare_proxy_chunks(video_url, chunk_seconds=2700)
    part_reports = []

    for idx, (chunk_path, offset_sec) in enumerate(chunks, 1):
        uploaded_file = None
        try:
            uploaded_file = upload_to_gemini(client, chunk_path)
            part_note = (
                f"\n\n[Not: Bu video parça {idx}/{len(chunks)}. Zaman damgalarını videonun {offset_sec // 60}. dakikasından itibaren hesaplayarak yaz.]"
                if len(chunks) > 1 else ""
            )
            print(f"[Analiz] Parça {idx}/{len(chunks)} kurgu stili açısından inceleniyor...")

            response = _generate_with_resilience(
                client=client,
                models=models,
                contents=[uploaded_file, EDITING_ANALYSIS_PROMPT + part_note],
                config=types.GenerateContentConfig(temperature=0.3)
            )
            part_reports.append(response.text)
        finally:
            if uploaded_file:
                client.files.delete(name=uploaded_file.name)

    final_report = "\n\n---\n\n".join(part_reports)
    out_file = Path(f"kurgu_raporu_{report_name}.md")
    out_file.write_text(final_report, encoding="utf-8")
    print(f"\nTamamlandı! Kurgu analiz raporu kaydedildi: {out_file.resolve()}")


if __name__ == "__main__":
    run_editing_style_report(
        video_url="https://www.youtube.com/watch?v=kJpPM1_LfJM",
        report_name="test_2"
    )
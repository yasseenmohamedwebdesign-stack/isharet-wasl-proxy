import os
import time
import tempfile
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import PlainTextResponse
from google import genai

app = FastAPI(title="Isharet Wasl Video Translator Proxy")

# يقرأ مفتاح API من متغيرات البيئة (Environment Variables) لحمايته
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    raise RuntimeError("يرجى إضافة متغير البيئة GEMINI_API_KEY في إعدادات المنصة.")

client = genai.Client(api_key=GEMINI_API_KEY)

@app.get("/")
def home():
    return {"status": "running", "service": "Isharet Wasl Video Proxy"}

@app.post("/translate-video", response_class=PlainTextResponse)
async def translate_video(request: Request):
    # قراءة بايتات الفيديو الخام القادمة من Web1.PostFile في Kodular
    video_bytes = await request.body()
    if not video_bytes:
        raise HTTPException(status_code=400, detail="لم يتم استلام أي بيانات فيديو.")

    # حفظ الفيديو في ملف مؤقت بصيغة mp4
    temp_path = None
    uploaded_file = None

    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4") as tmp:
            tmp.write(video_bytes)
            temp_path = tmp.name

        # 1. رفع الفيديو إلى خوادم Gemini عبر Files API
        uploaded_file = client.files.upload(file=temp_path)

        # 2. الانتظار حتى تصبح حالة الفيديو ACTIVE (جاهز للتحليل)
        max_wait = 60  # ثانية كحد أقصى
        waited = 0
        while uploaded_file.state.name == "PROCESSING" and waited < max_wait:
            time.sleep(2)
            waited += 2
            uploaded_file = client.files.get(name=uploaded_file.name)

        if uploaded_file.state.name != "ACTIVE":
            raise HTTPException(
                status_code=500,
                detail=f"تعذر تجهيز الفيديو للمعالجة: {uploaded_file.state.name}"
            )

        # 3. إرسال الفيديو للنموذج مع توجيه الترجمة بالعربية الفصحى
        prompt = (
    ".أنت أداة ترجمة داخل تطبيق إشارة وصل\n"
    ".شاهد حركة اليد وتعبيرات الوجه والجسد في الفيديو كاملاً\n"
    ".إذا كان المقطع يحتوي على سلسلة إشارات متتابعة، فترجمه إلى جملة عربية فصحى قصيرة ومفهومة تعبّر عن المعنى الكامل، "
    ".ولا تكتفِ بكلمة واحدة إلا إذا كان المقطع يتضمن إشارة مفردة فقط\n"
    "اكتب الترجمة فقط دون مقدمات أو ترحيب أو شرح أو علامات تنصيص\n"
    ".إذا لم تتضح الإشارة، فاكتب: غير واضحة"
)

        response = client.models.generate_content(
    model="gemini-3.5-flash-lite",
    contents=[uploaded_file, prompt]
)

        translation_text = (response.text or "غير واضحة").strip()
        return PlainTextResponse(content=translation_text, status_code=200)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"خطأ أثناء الترجمة: {str(e)}")

    finally:
        # 4. حذف الملف المؤقت من الخادم ومن خوادم Gemini لحماية الخصوصية
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
        if uploaded_file:
            try:
                client.files.delete(name=uploaded_file.name)
            except Exception:
                pass

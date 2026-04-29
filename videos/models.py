from django.db import models

class Video(models.Model):
    youtube_id = models.CharField(max_length=100, unique=True)
    titulo = models.CharField(max_length=255)
    descripcion = models.TextField(blank=True, null=True)
    thumbnail_url = models.URLField()
    fecha_publicacion = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.titulo
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from django.conf import settings

class YouTubeService:
    def __init__(self, credentials=None):
        if credentials:
            self.youtube = build(
                settings.YOUTUBE_API_SERVICE_NAME,
                settings.YOUTUBE_API_VERSION,
                credentials=credentials
            )
        else:
            self.youtube = build(
                settings.YOUTUBE_API_SERVICE_NAME,
                settings.YOUTUBE_API_VERSION,
                developerKey=settings.YOUTUBE_API_KEY
            )

    def buscar_videos(self, query, max_results=9):
        try:
            response = self.youtube.search().list(
                q=query, part='id,snippet', maxResults=max_results, type='video'
            ).execute()
            videos = []
            for item in response.get('items', []):
                videos.append({
                    'id': item['id']['videoId'],
                    'titulo': item['snippet']['title'],
                    'thumbnail': item['snippet']['thumbnails']['high']['url'],
                    'canal': item['snippet']['channelTitle'],
                    'descripcion': item['snippet']['description']
                })
            return videos
        except Exception as e:
            print(f"Error búsqueda: {e}")
            return []

    def obtener_detalles(self, video_id):
        try:
            response = self.youtube.videos().list(
                part='snippet,statistics,player', id=video_id
            ).execute()
            if response['items']:
                return response['items'][0]
            return None
        except Exception:
            return None

    def subir_video(self, ruta_archivo, titulo, descripcion):
        try:
            body = {
                'snippet': {
                    'title': titulo,
                    'description': descripcion,
                    'categoryId': '22',
                    'tags': ['Django', 'Test']
                },
                'status': {
                    'privacyStatus': 'public', 
                    'selfDeclaredMadeForKids': False
                }
            }
            
            media = MediaFileUpload(ruta_archivo, chunksize=-1, resumable=True)
            
            request = self.youtube.videos().insert(
                part=','.join(body.keys()),
                body=body,
                media_body=media
            )
            
            response = None
            while response is None:
                status, response = request.next_chunk()
                if status:
                    print(f"Subiendo... {int(status.progress() * 100)}%")
            return response

        except Exception as e:
            print(f"Error subida: {e}")
            return None


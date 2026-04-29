
from googleapiclient.discovery import MediaFileUpload, build  # Constructor de servicio Google
from django.conf import settings 
from django.core.cache import cache # Configuración
from datetime import datetime
import hashlib
import isodate  # Para parsear duración ISO 8601
import logging 
logger = logging.getLogger(__name__)

class YouTubeService:
    """Servicio YouTube Data API v3 - Optimizado 2026"""
    
    # 1. Agregamos credentials=None a los parámetros
    def __init__(self, api_key=None, credentials=None):
        
        # 2. Si le pasamos credenciales (usuario logueado / OAuth)
        if credentials:
            self.youtube = build(
                settings.YOUTUBE_API_SERVICE_NAME,
                settings.YOUTUBE_API_VERSION,
                credentials=credentials
            )
            
        # 3. Si NO hay credenciales, usamos la API Key (búsqueda pública)
        else:
            self.api_key = api_key or settings.YOUTUBE_API_KEY
            self.youtube = build(
                settings.YOUTUBE_API_SERVICE_NAME,
                settings.YOUTUBE_API_VERSION,
                developerKey=self.api_key
            )

    def subir_video(self, ruta_archivo, titulo, descripcion, categoria_id="22", estado_privacidad="public"):
        """
        Sube un video físico a YouTube usando las credenciales del usuario.
        """
        try:
            # 1. Preparamos los metadatos del video
            body = {
                'snippet': {
                    'title': titulo,
                    'description': descripcion,
                    'categoryId': categoria_id
                },
                'status': {
                    'privacyStatus': estado_privacidad # Puede ser 'public', 'private', o 'unlisted'
                }
            }

            # 2. Preparamos el archivo físico
            media = MediaFileUpload(ruta_archivo, chunksize=-1, resumable=True)

            # 3. Hacemos la petición de subida a Google
            request = self.youtube.videos().insert(
                part=",".join(body.keys()),
                body=body,
                media_body=media
            )
            
            # 4. Ejecutamos y guardamos la respuesta
            response = request.execute()
            return response
            
        except Exception as e:
            # Si algo falla, lanzamos el error para que tu vista (views.py) lo atrape
            raise Exception(f"Error al comunicar con YouTube: {str(e)}")

    def buscar_videos(self, query, max_resultados=10, orden='relevance'):
        """
        Busca videos en YouTube
        
        Args:
            query: Texto a buscar
            max_resultados: Cantidad máxima de resultados (1-50)
            orden: relevance, date, rating, title, viewCount
        
        Returns:
            list: Lista de diccionarios con información de videos
        """
        
        # Llamar endpoint search.list
        search_response = self.youtube.search().list(  # Ejecuta búsqueda
            q=query,  # Término de búsqueda
            part='snippet',  # Partes a retornar
            type='video',  # Solo videos (no canales ni playlists)
            maxResults=max_resultados,  # Límite de resultados
            order=orden,  # Criterio de ordenamiento
            regionCode='HN'  # Región Honduras (opcional)
        ).execute()  # Ejecuta la petición
        
        # Extraer IDs de videos encontrados
        video_ids = [item['id']['videoId'] for item in search_response.get('items', [])]  # Lista de IDs
        
        # Obtener detalles completos de los videos
        if video_ids:
            videos_detalle = self.obtener_detalles_videos(video_ids)  # Llama método interno
            return videos_detalle
        
        return []  # Sin resultados
    
    def buscar_videos_con_cache(self, query, max_results=10):
        """Busca videos con caché automático (2026 feature)"""
        
        # Generar clave de caché única
        cache_key = f"youtube_search_{hashlib.md5(query.encode()).hexdigest()}"
        
        # Intentar obtener de caché
        cached_result = cache.get(cache_key)
        if cached_result:
            logger.info(f"✅ Cache HIT: {query}")
            return cached_result
        
        # Si no existe en caché, llamar a API
        logger.info(f"🔍 API CALL: {query}")
        
        search_response = self.youtube.search().list(
            q=query,
            part='id,snippet',
            type='video',
            maxResults=max_results,
            order='relevance',
            regionCode='MX'  # México
        ).execute()
        
        resultados = search_response.get('items', [])
        
        # Guardar en caché por 1 hora
        cache.set(cache_key, resultados, timeout=3600)
        
        return resultados
    
    def obtener_detalle_video(self, video_ids):
        """
        Obtiene información detallada de videos
        
        Args:
            video_ids: Lista de IDs de videos o string único
        
        Returns:
            list: Información completa de videos
        """
        
        # Convertir a lista si es string
        if isinstance(video_ids, str):
            video_ids = [video_ids]  # Convierte a lista
        
        # Llamar endpoint videos.list
        videos_response = self.youtube.videos().list(  # Obtiene detalles
            id=','.join(video_ids),  # IDs separados por coma
            part='snippet,contentDetails,statistics'  # Incluye snippet, duración y stats
        ).execute()
        
        videos = []  # Lista para almacenar resultados
        
        for item in videos_response.get('items', []):  # Itera resultados
            snippet = item['snippet']  # Información básica
            statistics = item.get('statistics', {})  # Estadísticas (puede no existir)
            content = item['contentDetails']  # Detalles de contenido
            
            # Parsear duración ISO 8601 (PT15M30S → 15:30)
            duracion_iso = content.get('duration', 'PT0S')  # Obtiene duración
            duracion_segundos = isodate.parse_duration(duracion_iso).total_seconds()  # Convierte a segundos
            
            video_data = {  # Construye diccionario con datos
                'youtube_id': item['id'],  # ID del video
                'titulo': snippet['title'],  # Título
                'descripcion': snippet['description'],  # Descripción
                'canal_id': snippet['channelId'],  # ID del canal
                'canal_nombre': snippet['channelTitle'],  # Nombre del canal
                'fecha_publicacion': datetime.fromisoformat(  # Convierte a datetime
                    snippet['publishedAt'].replace('Z', '+00:00')
                ),
                'url_thumbnail': snippet['thumbnails']['high']['url'],  # Miniatura alta resolución
                'url_video': f"https://www.youtube.com/watch?v={item['id']}",  # URL completa
                'duracion': duracion_iso,  # Duración en formato ISO
                'duracion_segundos': int(duracion_segundos),  # Duración en segundos
                'vistas': int(statistics.get('viewCount', 0)),  # Visualizaciones
                'likes': int(statistics.get('likeCount', 0)),  # Me gusta
                'comentarios': int(statistics.get('commentCount', 0)),  # Comentarios
                'etiquetas': ','.join(snippet.get('tags', [])),  # Tags separados por coma
            }
            
            videos.append(video_data)  # Agrega a la lista
        
        return videos  # Retorna lista de videos
    
    def obtener_videos_canal(self, canal_id, max_resultados=20):
        """Obtiene videos de un canal específico"""
        
        search_response = self.youtube.search().list(
            channelId=canal_id,  # Filtrar por canal
            part='id',
            type='video',
            order='date',  # Más recientes primero
            maxResults=max_resultados
        ).execute()
        
        video_ids = [item['id']['videoId'] for item in search_response.get('items', [])]
        
        if video_ids:
            return self.obtener_detalles_videos(video_ids)
        
        return []
    
    def obtener_estadisticas_mejoradas(self, video_id):
        """Obtiene estadísticas con métricas 2026"""
        
        response = self.youtube.videos().list(
            part='snippet,contentDetails,statistics,topicDetails',
            id=video_id
        ).execute()
        
        if not response['items']:
            return None
        
        video = response['items'][0]
        stats = video.get('statistics', {})
        
        return {
            'views': int(stats.get('viewCount', 0)),
            'likes': int(stats.get('likeCount', 0)),
            'comments': int(stats.get('commentCount', 0)),
            'engagement_rate': self._calcular_engagement(stats),  # 🆕 2026
        }
    
    def _calcular_engagement(self, stats):
        """Calcula tasa de engagement (2026 metric)"""
        views = int(stats.get('viewCount', 0))
        if views == 0:
            return 0.0
        
        likes = int(stats.get('likeCount', 0))
        comments = int(stats.get('commentCount', 0))
        
        engagement = ((likes + comments) / views) * 100
        return round(engagement, 2)
    
def subir_video_con_thumbnail(youtube, video_file, thumbnail_file, metadata):
    # 1. Subir video
    media = MediaFileUpload(video_file, resumable=True)
    request = youtube.videos().insert(
        part='snippet,status',
        body={
            'snippet': metadata,
            'status': {'privacyStatus': 'public'}
        },
        media_body=media
    )
    
    response = request.execute()
    video_id = response['id']
    
    # 2. Subir thumbnail (requiere scope adicional)
    youtube.thumbnails().set(
        videoId=video_id,
        media_body=MediaFileUpload(thumbnail_file)
    ).execute()
    
    return video_id

def crear_playlist_automatica(youtube, titulo, descripcion, video_ids):
    # 1. Crear playlist
    playlist_response = youtube.playlists().insert(
        part='snippet,status',
        body={
            'snippet': {
                'title': titulo,
                'description': descripcion
            },
            'status': {'privacyStatus': 'public'}
        }
    ).execute()
    
    playlist_id = playlist_response['id']
    
    # 2. Agregar videos a playlist
    for video_id in video_ids:
        youtube.playlistItems().insert(
            part='snippet',
            body={
                'snippet': {
                    'playlistId': playlist_id,
                    'resourceId': {
                        'kind': 'youtube#video',
                        'videoId': video_id
                    }
                }
            }
        ).execute()
    
    return playlist_id

def obtener_analytics_videos(youtube,channel_id):
    # Obtener videos del canal
    videos_response = youtube.search().list(
        channelId=channel_id,
        part='id',
        type='video',
        maxResults=50
    ).execute()
    
    video_ids = [item['id']['videoId'] for item in videos_response['items']]
    
    # Obtener estadísticas (batch)
    stats_response = youtube.videos().list(
        part='snippet,statistics',
        id=','.join(video_ids)
    ).execute()
    
    analytics = []
    for video in stats_response['items']:
        analytics.append({
            'titulo': video['snippet']['title'],
            'views': int(video['statistics'].get('viewCount', 0)),
            'likes': int(video['statistics'].get('likeCount', 0)),
            'comentarios': int(video['statistics'].get('commentCount', 0)),
            'fecha_publicacion': video['snippet']['publishedAt']
        })
    
    # Ordenar por views
    analytics.sort(key=lambda x: x['views'], reverse=True)
    
    return analytics


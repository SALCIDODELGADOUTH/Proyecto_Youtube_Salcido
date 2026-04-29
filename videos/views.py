import os
from django.shortcuts import render, redirect
from django.conf import settings
from django.core.files.storage import FileSystemStorage
import google_auth_oauthlib
from .youtube_service import YouTubeService
from django.contrib import messages
from googleapiclient.discovery import build
from .models import Video
from functools import wraps
from google_auth_oauthlib.flow import InstalledAppFlow
from google.oauth2.credentials import Credentials
import logging  
import re
from googleapiclient.http import MediaFileUpload

logger = logging.getLogger(__name__)

def require_youtube_auth(view_func):
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if 'youtube_credentials' not in request.session:
            from django.contrib import messages
            messages.warning(request, 'Debes conectar tu cuenta de YouTube para acceder a esta función.')
            return redirect('videos:oauth_authorize')
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def inicio(request):
    """Lógica de Inicio adaptada al diseño de la guía"""
    query = request.GET.get('q')
    videos = []
    
    # 1. Obtener videos de tu base de datos local para las estadísticas
    mis_videos_locales = Video.objects.all()
    total_videos = mis_videos_locales.count()
    
    # 2. Si hay una búsqueda, usamos tu Service actual
    if query:
        service = YouTubeService()
        videos = service.buscar_videos(query)
    else:
        # Si no hay búsqueda, podemos mostrar tus videos guardados 
        # para que la página no empiece vacía (como pide la guía)
        videos = mis_videos_locales

    # 3. Preparamos el contexto con los nombres exactos del HTML de la guía
    contexto = {
        'videos': videos, 
        'query': query,
        'total_videos': total_videos,
        'total_views': "1.2K", # Puedes poner un dato estático o calcularlo si tienes el campo
        'total_likes': "450",  # Igual aquí, para que luzca como en la guía
    }
    
    return render(request, 'videos/inicio.html', contexto)

def detalle_video(request, video_id):
    service = YouTubeService()
    detalles = service.obtener_detalle_video(video_id)
    
    # 1. Sacamos el primer elemento de la lista (el diccionario con los datos)
    video_info = detalles[0] if detalles else None
    
    if request.method == "POST" and video_info:
        # 2. Usamos video_info y las llaves en español que devuelve tu servicio
        Video.objects.get_or_create(
            youtube_id=video_id,
            defaults={
                'titulo': video_info.get('titulo', 'Sin título'),
                'thumbnail_url': video_info.get('url_thumbnail', ''),
                'descripcion': video_info.get('descripcion', '')
            }
        )
        return redirect('mis_videos')
        
    # 3. Mandamos video_info a la plantilla en lugar de la lista completa
    return render(request, 'videos/detalle_video.html', {'video': video_info, 'video_id': video_id})
def mis_videos(request):
    videos = Video.objects.all().order_by('-fecha_publicacion')
    return render(request, 'videos/mis_videos.html', {'videos': videos})

def oauth_login(request):
    flow = google_auth_oauthlib.flow.Flow.from_client_config(
        {"web": {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }}, scopes=settings.YOUTUBE_SCOPES)
    flow.redirect_uri = settings.GOOGLE_REDIRECT_URI
    
    auth_url, state = flow.authorization_url(access_type='offline')
    
    request.session['state'] = state
    
    # --- NUEVO: Guardamos la llave para usarla al regresar en el callback ---
    request.session['code_verifier'] = flow.code_verifier
    # ------------------------------------------------------------------------
    
    return redirect(auth_url)

def oauth_callback(request):
    state = request.session.get('state')
    # --- NUEVO: Recuperamos la llave de la sesión ---
    code_verifier = request.session.get('code_verifier')
    flow = google_auth_oauthlib.flow.Flow.from_client_config(
        {"web": {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }}, scopes=settings.YOUTUBE_SCOPES, state=state)
    flow.redirect_uri = settings.GOOGLE_REDIRECT_URI
    # --- NUEVO: Le inyectamos la llave al flow y permitimos HTTP local ---
    if code_verifier:
        flow.code_verifier = code_verifier
        
    if 'http://' in request.build_absolute_uri():
        os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'
    # ---------------------------------------------------------------------

    flow.fetch_token(authorization_response=request.build_absolute_uri())
    creds = flow.credentials
    request.session['credentials'] = {
        'token': creds.token, 'refresh_token': creds.refresh_token,
        'token_uri': creds.token_uri, 'client_id': creds.client_id,
        'client_secret': creds.client_secret, 'scopes': creds.scopes
    }
    return redirect('videos:mis_videos')


def subir_video(request):
    if not request.session.get('credentials'):
        return redirect('videos:oauth_authorize')
    
    mensaje = None
    if request.method == 'POST':
        titulo = request.POST.get('titulo')
        desc = request.POST.get('descripcion')
        video_file = request.FILES.get('video')

        if video_file and titulo:
            fs = FileSystemStorage()
            filename = fs.save(video_file.name, video_file)
            path = fs.path(filename)
            try:
                creds = Credentials(**request.session['credentials'])
                service = YouTubeService(credentials=creds)
                res = service.subir_video(path, titulo, desc)
                if res and 'id' in res:
                    mensaje = f"✅ Subido! ID: {res['id']}"
                    
                    # --- INICIO DE LO QUE SE AGREGÓ PARA EL CONTADOR ---
                    # Esto guarda el video en tu base de datos para que el Dashboard lo cuente
                    Video.objects.create(
                        youtube_id=res['id'],
                        titulo=titulo,
                        descripcion=desc,
                        thumbnail_url=f"https://img.youtube.com/vi/{res['id']}/hqdefault.jpg"
                    )
                    # --- FIN DE LO QUE SE AGREGÓ ---
                    
                else: 
                    mensaje = "❌ Error en API"
            except Exception as e: 
                mensaje = f"❌ Error: {e}"
            finally: 
                if os.path.exists(path): 
                    os.remove(path)
    
    return render(request, 'videos/subir_video.html', {'mensaje': mensaje})


#@require_youtube_auth
def oauth_authorize(request):
    # Usamos tu método from_client_config en lugar del archivo de secretos
    flow = google_auth_oauthlib.flow.Flow.from_client_config(
        {"web": {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }}, scopes=settings.YOUTUBE_SCOPES)
        
    flow.redirect_uri = settings.GOOGLE_REDIRECT_URI
    
    auth_url, state = flow.authorization_url(access_type='offline')
    
    # Guardamos el state y el code_verifier en la sesión
    request.session['state'] = state
    request.session['code_verifier'] = flow.code_verifier
    
    return redirect(auth_url)

def oauth_logout(request):
    """Elimina las credenciales de YouTube de la sesión del usuario"""
    # Borramos los datos de la 'mochila' (sesión)
    if 'youtube_credentials' in request.session:
        del request.session['youtube_credentials']
    if 'youtube_user_info' in request.session:
        del request.session['youtube_user_info']
    
    messages.success(request, "✅ Sesión de YouTube cerrada correctamente.")
    return redirect('videos:inicio')

import re
import logging
from django.shortcuts import render
from django.conf import settings
from googleapiclient.discovery import build

# Inicializamos el logger fuera de la función
logger = logging.getLogger(__name__)

def buscar_videos(request):
    query = request.GET.get('q', '')
    resultados = []
    mensaje = None

    if query:
        try:
            # Aquí llamamos a la API
            youtube = build(settings.YOUTUBE_API_SERVICE_NAME, 
                            settings.YOUTUBE_API_VERSION, 
                            developerKey=settings.YOUTUBE_API_KEY)
            
            search_response = youtube.search().list(
                q=query,
                part='snippet',
                type='video',
                order='date', # Para que salgan los tuyos primero
                maxResults=12
            ).execute()
            
            resultados = search_response.get('items', [])
        except Exception as e:
            mensaje = f"Error: {str(e)}"

    return render(request, 'videos/buscar.html', {
        'query': query,
        'resultados': resultados,
        'mensaje': mensaje
    })

@require_youtube_auth
def procesar_subida(request):
    """Sube video a YouTube usando OAuth del usuario"""
    
    if request.method == 'POST':
        # Definimos temp_path fuera del try para poder borrarlo en el finally si algo falla
        temp_path = "" 
        try:
            # 1. Obtener credenciales de la sesión
            creds_data = request.session.get('youtube_credentials')
            credentials = Credentials(**creds_data)
            
            youtube = build('youtube', 'v3', credentials=credentials)
            
            # 2. Obtener datos del formulario
            video_file = request.FILES.get('video')
            if not video_file:
                messages.error(request, "Por favor, selecciona un archivo de video.")
                return redirect('videos:subir_video')

            titulo = request.POST.get('titulo', 'Video sin título')
            descripcion = request.POST.get('descripcion', '')
            
            # 3. Guardar temporalmente (Ruta compatible con Windows y Linux)
            # Usamos BASE_DIR para evitar el error de la carpeta /tmp/
            temp_path = os.path.join(settings.BASE_DIR, video_file.name)
            
            with open(temp_path, 'wb+') as f:
                for chunk in video_file.chunks():
                    f.write(chunk)
            
            # 4. Metadata del video
            body = {
                'snippet': {
                    'title': titulo,
                    'description': descripcion,
                    'categoryId': '22'  # 'People & Blogs' es más aceptado que '27'
                },
                'status': {
                    'privacyStatus': 'public' # Cambiado a public para que lo veas de inmediato
                }
            }
            
            # 5. Configurar la subida (Añadido mimetype para mayor seguridad)
            media = MediaFileUpload(temp_path, mimetype='video/*', resumable=True)
            
            request_upload = youtube.videos().insert(
                part='snippet,status',
                body=body,
                media_body=media
            )
            
            # 6. Ejecutar subida
            response = request_upload.execute()
            
            # Borrar el archivo después de subirlo
            if os.path.exists(temp_path):
                os.remove(temp_path)
            
            messages.success(request, f'✅ ¡Video subido con éxito! ID de YouTube: {response["id"]}')
            return redirect('videos:mis_videos')
            
        except Exception as e:
            # Si hubo error y el archivo quedó a medias, lo borramos
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)
            
            # Imprime esto en tu consola de VS Code para ver el error real (si es CUOTA o PERMISOS)
            print(f"DEBUG ERROR SUBIDA: {str(e)}")
            messages.error(request, f'❌ Error en la subida: {str(e)}')
    
    return render(request, 'videos/subir_video.html')
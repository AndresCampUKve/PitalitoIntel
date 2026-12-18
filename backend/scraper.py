import urllib.request
import urllib.parse
import json
import uuid
import datetime
import xml.etree.ElementTree as ET
import os
import platform
import subprocess
from dotenv import load_dotenv

# Cargar variables de entorno desde .env
load_dotenv()

# ==========================================
# CONFIGURACIÓN SUPABASE
# ==========================================
SB_URL = os.getenv('SUPABASE_URL')
SB_KEY = os.getenv('SUPABASE_KEY')

if not SB_URL or not SB_KEY:
    print("[ERROR] No se encontraron las credenciales de Supabase en el archivo .env")
    exit(1)

HEADERS = {
    'apikey': SB_KEY,
    'Authorization': f'Bearer {SB_KEY}',
    'Content-Type': 'application/json',
    'Prefer': 'return=representation'
}

# ==========================================
# MOTOR C++ — Inteligencia Financiera
# ==========================================

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
MOTOR_SRC  = os.path.join(SCRIPT_DIR, 'motor.cpp')
MOTOR_BIN  = os.path.join(SCRIPT_DIR, 'motor.exe' if platform.system() == 'Windows' else 'motor')

def compile_motor():
    """Compila motor.cpp si g++ está disponible, de lo contrario usa fallback Python."""
    if not os.path.exists(MOTOR_SRC):
        print("[MOTOR] No se encontró motor.cpp.")
        return False

    needs_compile = (
        not os.path.exists(MOTOR_BIN) or
        os.path.getmtime(MOTOR_SRC) > os.path.getmtime(MOTOR_BIN)
    )

    if needs_compile:
        print("[MOTOR C++] Intentando compilar motor.cpp con g++ ...")
        try:
            result = subprocess.run(
                ['g++', '-O2', '-o', MOTOR_BIN, MOTOR_SRC, '-lm'],
                capture_output=True, text=True
            )
            if result.returncode == 0:
                print("[MOTOR C++] Compilacion exitosa ✓")
                return True
            else:
                print(f"[MOTOR] Error de compilacion C++.")
        except FileNotFoundError:
            print("[MOTOR] G++ no encontrado. Se activara el fallback de Python.")
        except Exception as e:
            print(f"[MOTOR] Error inesperado en compilacion: {e}")
    else:
        if os.path.exists(MOTOR_BIN):
            print("[MOTOR C++] Binario existente listo.")
            return True
    return False

def call_motor(cafe: float, trm: float, banrep: float):
    """Ejecuta el motor C++ y parsea su salida JSON. Retorna dict o None."""
    if not os.path.exists(MOTOR_BIN):
        return None
    try:
        result = subprocess.run(
            [MOTOR_BIN, str(cafe), str(trm), str(banrep)],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            print(f"[MOTOR C++] Score={data['score']}  Clima={data['clima']}  Liquidez={data['liquidez_pct']}%")
            print(f"            Cafe: {data['senal_cafe']}")
            print(f"            TRM:  {data['senal_trm']}")
            print(f"            Proyeccion 7d={data['proyeccion_7d']}  30d={data['proyeccion_30d']}")
            print(f"            Recomendacion: {data['recomendacion']}")
            return data
        else:
            print(f"[MOTOR] Error ejecución: {result.stderr}")
    except Exception as e:
        print(f"[MOTOR] Excepción al ejecutar motor: {e}")
    return None

def calcular_score_python(trm: float, cafe: float, banrep: float):
    """Fallback Python si g++ no está instalado."""
    score = 0
    if cafe < 1200000:   score += 50
    elif cafe < 1500000: score += 30
    elif cafe < 1750000: score += 15
    elif cafe < 2000000: score += 5

    if trm > 5000:   score += 30
    elif trm > 4500: score += 20
    elif trm > 4200: score += 10

    if banrep > 12:  score += 20
    elif banrep > 9: score += 12
    elif banrep > 6: score += 5

    score = min(max(score, 5), 95)
    if score <= 35:   clima = "Bonanza"
    elif score <= 65: clima = "Estabilidad"
    else:             clima = "Tormenta"
    return score, clima


def fetch_trm():
    """Obtiene la TRM actual de Datos Abiertos Colombia."""
    print("Obteniendo TRM...")
    try:
        url = "https://www.datos.gov.co/resource/32sa-8pi3.json?$limit=1&$order=vigenciadesde%20DESC"
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req) as response:
            data = json.loads(response.read().decode('utf-8'))
            if data and len(data) > 0:
                trm = float(data[0]['valor'])
                print(f"TRM obtenida: ${trm}")
                return trm
    except Exception as e:
        print(f"Error obteniendo TRM: {e}")
    return 4100.00  # Fallback

def fetch_coffee_price():
    """Obtiene el precio real del café desde la web oficial de la FNC."""
    print("Obteniendo Precio del Café desde la FNC...")
    try:
        url = "https://federaciondecafeteros.org/wp/"
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req) as response:
            html = response.read().decode('utf-8')
            # Buscar el patrón "$2.345.000" después de "Precio interno de referencia"
            import re
            match = re.search(r'Precio interno de referencia.*?\$([\d\.]+)', html, re.DOTALL)
            if match:
                precio_str = match.group(1).replace('.', '')
                precio = float(precio_str)
                print(f"Precio Café (FNC): ${precio}")
                return precio
            else:
                print("No se encontró el patrón de precio en la FNC.")
    except Exception as e:
        print(f"Error obteniendo precio FNC: {e}")
    
    # Fallback si falla el scrap (usando rango histórico realista)
    print("Usando precio de respaldo...")
    return 2150000.0

def fetch_news():
    """Lee RSS de La República."""
    print("Obteniendo Noticias de Economía...")
    noticias = []
    try:
        url = "https://www.larepublica.co/rss"
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req) as response:
            root = ET.fromstring(response.read())
            for i, item in enumerate(root.findall('./channel/item')):
                if i >= 5: break
                titulo = item.find('title').text if item.find('title') is not None else 'Sin título'
                link   = item.find('link').text  if item.find('link')  is not None else '#'
                noticias.append({
                    "id":     str(uuid.uuid4()),
                    "titulo": titulo,
                    "fuente": "La República",
                    "fecha":  datetime.datetime.now().isoformat(),
                    "enlace": link
                })
                print(f"- {titulo}")
    except Exception as e:
        print(f"Error leyendo noticias RSS: {e}")
        print("-> No se guardan noticias hoy (no se inventan datos de respaldo).")
    return noticias

def noticia_existe(enlace):
    """True si ya hay una noticia con ese enlace (evita duplicados diarios)."""
    if not enlace or enlace == '#':
        return False
    try:
        url = f"{SB_URL}/rest/v1/noticias?enlace=eq.{urllib.parse.quote(enlace, safe='')}&select=id"
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req) as r:
            return len(json.loads(r.read())) > 0
    except Exception as e:
        print(f"-> No se pudo verificar duplicado: {e}")
        return False


def guardar_noticias(noticias):
    """Guarda solo noticias. El clima diario lo registra el agente de pitalito-intel
    (tabla clima_historico); este script ya no escribe ahí para no mezclar fórmulas."""
    print("Insertando Noticias...")
    nuevas = 0
    errores = 0
    for n in noticias:
        if noticia_existe(n['enlace']):
            print(f"-> Ya existe: {n['titulo'][:45]}...")
            continue
        try:
            req = urllib.request.Request(
                f"{SB_URL}/rest/v1/noticias",
                data=json.dumps(n).encode('utf-8'),
                headers=HEADERS, method='POST'
            )
            urllib.request.urlopen(req)
            nuevas += 1
            print(f"-> Noticia: {n['titulo'][:45]}...")
        except Exception as e:
            errores += 1
            print(f"-> Error: {e}")
    print(f"Noticias nuevas: {nuevas} | errores: {errores}")
    return errores == 0


if __name__ == "__main__":
    print(f"\n{'='*56}")
    print(f"  * BONANZA - Motor de Inteligencia Financiera")
    print(f"  {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Pitalito, Huila")
    print(f"{'='*56}\n")

    # El clima (TRM, café, BanRep, score) lo registra el agente diario de pitalito-intel.
    # Este script solo recolecta noticias.
    novedades = fetch_news()
    ok = guardar_noticias(novedades)
    if not ok:
        exit(1)

    print(f"\n{'='*56}")
    print(f"  Recoleccion completada. * Bonanza actualizado.")
    print(f"{'='*56}\n")

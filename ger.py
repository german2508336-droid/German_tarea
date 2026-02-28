import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from PIL import Image, ImageTk, ImageDraw, ImageFont
import sqlite3
import os
import pandas as pd
from datetime import datetime
import sys
import threading
import random
import time
import shutil

# --- CONFIGURACIÓN PARA TRABAJO EN EQUIPO (RUTA FIJA) ---
import sys
import os

# 1. AQUÍ ESCRIBE TU RUTA COMPARTIDA REAL
# Ejemplo: r"C:\Users\TuUsuario\Google Drive\ALMACEN_COMPARTIDO"
RUTA_COMPARTIDA = r"G:\Mi unidad\ALMACEN_COMPARTIDO"
# --- Lógica de Selección de Ruta ---
if os.path.exists(RUTA_COMPARTIDA):
    # Si encuentra la carpeta de la nube, úsala como base
    BASE_DIR = RUTA_COMPARTIDA
    print(f"✅ CONECTADO A NUBE: {BASE_DIR}")
else:
    # Si NO la encuentra, usa la carpeta local de la PC (Respaldo)
    if getattr(sys, 'frozen', False):
        BASE_DIR = os.path.dirname(sys.executable)
    else:
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    print("⚠️ NO SE ENCONTRÓ RUTA COMPARTIDA, USANDO MODO LOCAL")

# --- Definición de Archivos (Se crean donde sea que esté BASE_DIR) ---
CARPETA_FOTOS = os.path.join(BASE_DIR, "FOTOS_PRODUCTOS")
NOMBRE_BD = os.path.join(BASE_DIR, "inventario.db")
ARCHIVO_ALIAS = os.path.join(BASE_DIR, "alias_categorias.json")  # Faltaba esta línea

# --- Crear carpeta de fotos si no existe ---
if not os.path.exists(CARPETA_FOTOS):
    try:
        os.makedirs(CARPETA_FOTOS)
        print("📁 Carpeta de fotos creada.")
    except Exception as e:
        print(f"Error creando carpeta: {e}")

print(f"--> SISTEMA (AUTO-SAVE COMPARTIDO). BD: {NOMBRE_BD}")


class InventarioApp:
    def __init__(self, root):
        self.root = root
        self.root.title("ALMACEN SOFI")
        self.root.geometry("1280x720")
        try:
            self.root.state('zoomed')
        except:
            pass

        # CAMBIO: Iniciamos sin usuario y sin rol (eliminado invitado por defecto)
        self.usuario_actual = ""
        self.rol_actual = ""
        self.permisos_actuales = []  # Lista para nuevos permisos

        self.panel_detalles_visible = False
        self.ventana_flotante = None
        self.ultimo_item_hover = None

        # Estado de bloqueo (Cache)
        self.sistema_bloqueado = False

        # Variables para el filtro de categorías
        self.cat_vars = {}
        self.lista_categorias_cache = []

        self.estilar_interfaz()

        # Variables Globales
        self.var_item = tk.StringVar()
        self.var_desc = tk.StringVar()
        self.var_cat = tk.StringVar()
        self.var_loc = tk.StringVar()
        self.var_stock = tk.IntVar(value=0)
        self.var_min = tk.IntVar(value=0)
        self.var_max = tk.IntVar(value=0)
        self.var_precio = tk.DoubleVar(value=0.0)
        self.var_unidad = tk.StringVar(value="PZA")

        # Variables Escáner
        self.var_scan_gest_code = tk.StringVar()
        self.var_scan_gest_qty = tk.StringVar(value="1")
        self.var_modo_scan = tk.StringVar(value="sumar")

        # Variables Auditoría
        self.datos_conteo = {}
        self.var_qty_scan = tk.IntVar(value=1)
        self.categoria_auditoria_actual = ""
        self.var_auditor_name = tk.StringVar()
        self.var_audit_date = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))

        # Variables Movimientos
        self.var_mov_usuario = tk.StringVar()
        self.var_mov_tipo = tk.StringVar(value="PRESTAMO")
        self.var_mov_cantidad = tk.IntVar(value=1)
        self.var_mov_comentario = tk.StringVar()

        # Arranque
        self.iniciar_bd()
        self.check_bloqueo_inicial()

        self.crear_interfaz_principal()
        self.habilitar_edicion_universal()
        self.configurar_atajos()

        self.bloquear_controles()
        # Forzar login inmediato
        self.root.after(100, self.mostrar_login)

        # INICIAR MONITOR DE NUBE (Cada 10 segundos)
        self.root.after(5000, self.verificar_carpeta_nube)

        # Actualizar fecha visual
        self.actualizar_fecha_datos_visual()

    def estilar_interfaz(self):
        style = ttk.Style()
        style.theme_use('clam')
        style.configure("Treeview", background="white", foreground="black", rowheight=30, fieldbackground="white",
                        font=("Segoe UI", 10))
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"), background="#263238", foreground="white")
        style.map("Treeview", background=[('selected', '#0288d1')])
        style.configure("TProgressbar", thickness=20)

    def animar_ventana(self, ventana):
        try:
            ventana.attributes('-alpha', 0.0)

            def fade_in(alpha):
                if alpha < 1.0:
                    alpha += 0.2
                    ventana.attributes('-alpha', alpha)
                    ventana.after(30, fade_in, alpha)

            fade_in(0.0)
        except:
            pass

    # --- BASE DE DATOS ---
    def conectar_bd(self):
        return sqlite3.connect(NOMBRE_BD)

    def iniciar_bd(self):
        con = self.conectar_bd()
        cur = con.cursor()

        # Tabla Inventario
        cur.execute("""CREATE TABLE IF NOT EXISTS inventario
                        (
                            item TEXT PRIMARY KEY,
                            descripcion TEXT,
                            categoria TEXT,
                            localizacion TEXT,
                            minimo INTEGER,
                            maximo INTEGER,
                            on_hand INTEGER
                        )""")

        try:
            cur.execute("ALTER TABLE inventario ADD COLUMN veces_buscado INTEGER DEFAULT 0")
        except:
            pass
        try:
            cur.execute("ALTER TABLE inventario ADD COLUMN precio REAL DEFAULT 0.0")
        except:
            pass
        try:
            cur.execute("ALTER TABLE inventario ADD COLUMN unidad TEXT DEFAULT 'PZA'")
        except:
            pass
        try:
            cur.execute("ALTER TABLE inventario ADD COLUMN last_updated TEXT DEFAULT ''")
        except:
            pass

        cur.execute("""CREATE TABLE IF NOT EXISTS usuarios
                        (
                            usuario TEXT PRIMARY KEY,
                            password TEXT,
                            rol TEXT,
                            estado TEXT DEFAULT 'ACTIVO'
                        )""")
        # NUEVO: Agregar columna permisos si no existe
        try:
            cur.execute("ALTER TABLE usuarios ADD COLUMN permisos TEXT DEFAULT ''")
        except:
            pass

        cur.execute("""CREATE TABLE IF NOT EXISTS asignaciones
                        (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            usuario TEXT,
                            categoria TEXT
                        )""")

        cur.execute("""CREATE TABLE IF NOT EXISTS historial_diferencias
                        (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            fecha TEXT,
                            item TEXT,
                            descripcion TEXT,
                            sistema INTEGER,
                            fisico INTEGER,
                            diferencia INTEGER
                        )""")

        cur.execute("""CREATE TABLE IF NOT EXISTS configuracion
                        (
                            clave TEXT PRIMARY KEY,
                            valor TEXT
                        )""")

        cur.execute("""CREATE TABLE IF NOT EXISTS movimientos
                        (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            fecha TEXT,
                            hora TEXT,
                            item TEXT,
                            descripcion TEXT,
                            usuario_responsable TEXT,
                            tipo_movimiento TEXT,
                            cantidad INTEGER,
                            stock_resultante INTEGER
                        )""")

        try:
            cur.execute("ALTER TABLE movimientos ADD COLUMN comentarios TEXT")
        except:
            pass

        try:
            cur.execute("INSERT OR IGNORE INTO usuarios VALUES ('admin', '1234', 'admin', 'ACTIVO', '')")
            cur.execute("INSERT OR IGNORE INTO configuracion VALUES ('audit_lock', '0')")
            cur.execute("INSERT OR IGNORE INTO configuracion VALUES ('cloud_path', '')")  # Ruta nube
            con.commit()
        except:
            pass
        con.close()

    def check_bloqueo_inicial(self):
        con = self.conectar_bd()
        try:
            val = con.execute("SELECT valor FROM configuracion WHERE clave='audit_lock'").fetchone()
            self.sistema_bloqueado = (val and val[0] == '1')
        except:
            pass
        con.close()

    def incrementar_popularidad(self, item_code):
        try:
            self.conectar_bd().execute("UPDATE inventario SET veces_buscado = veces_buscado + 1 WHERE item = ?",
                                       (item_code,)).connection.commit()
        except:
            pass

    def actualizar_fecha_datos_visual(self):
        try:
            con = self.conectar_bd()
            res = con.execute("SELECT MAX(last_updated) FROM inventario").fetchone()
            con.close()
            texto = f"📅 Datos al: {res[0]}" if (res and res[0]) else "📅 Datos: --"
            if hasattr(self, 'lbl_data_date'):
                self.lbl_data_date.config(text=texto)
        except:
            pass

    # --- INTERFAZ PRINCIPAL ---
    def crear_interfaz_principal(self):
        top_bar = tk.Frame(self.root, bg="#263238")
        top_bar.pack(side=tk.TOP, fill=tk.X)
        tk.Label(top_bar, text="ALMACEN", fg="#ffca28", bg="#263238", font=("Segoe UI", 16, "bold")).pack(
            side=tk.LEFT, padx=10, pady=5)

        self.lbl_status_lock = tk.Label(top_bar, text="", bg="#263238", font=("Arial", 12, "bold"))
        self.lbl_status_lock.pack(side=tk.LEFT, padx=20)

        fr_actions = tk.Frame(top_bar, bg="#263238")
        fr_actions.pack(side=tk.LEFT, padx=20)

        def btn_act(txt, cmd, bg_col):
            return tk.Button(fr_actions, text=txt, command=cmd, bg=bg_col, fg="white", font=("Segoe UI", 9, "bold"),
                             bd=0, padx=10, pady=2)

        # --- BOTÓN UNIFICADO DE CONFIGURACIÓN ---
        self.btn_menu_general = tk.Button(fr_actions, text="⚙️CONFIGURACIÓN", bg="#37474f", fg="white",
                                          font=("Segoe UI", 10, "bold"), command=self.mostrar_menu_general)
        self.btn_menu_general.pack(side=tk.LEFT, padx=5)

        # Galería como acceso directo
        self.btn_galeria = btn_act("🖼️ GALERÍA", self.abrir_galeria_fotos, "#d84315")
        self.btn_galeria.pack(side=tk.LEFT, padx=2)

        fr_user = tk.Frame(top_bar, bg="#263238")
        fr_user.pack(side=tk.RIGHT, padx=10)

        self.lbl_usuario = tk.Label(fr_user, text="SIN SESIÓN", fg="#ef5350", bg="#263238", font=("bold", 10))
        self.lbl_usuario.pack(side=tk.LEFT)
        tk.Button(fr_user, text="SALIR", bg="#d32f2f", fg="white", bd=0, command=self.cerrar_sesion).pack(side=tk.LEFT,
                                                                                                          padx=10)

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True)
        self.tab_gestion = tk.Frame(self.notebook, bg="#eceff1")
        self.notebook.add(self.tab_gestion, text="  📦 INVENTARIO  ")

        self.tab_movimientos = tk.Frame(self.notebook, bg="#eceff1")
        self.notebook.add(self.tab_movimientos, text="  🔄 PRÉSTAMOS / MOVIMIENTOS  ")

        self.tab_conteo = tk.Frame(self.notebook, bg="#eceff1")
        self.notebook.add(self.tab_conteo, text="📋INVENTARIO CIEGO")

        self.construir_tab_gestion()
        self.construir_tab_movimientos()
        self.construir_tab_conteo()

        self.actualizar_indicador_bloqueo()

    # --- MENÚ GENERAL DESPLEGABLE ---
    def mostrar_menu_general(self):
        # Crear menú popup
        menu = tk.Menu(self.root, tearoff=0)

        # Lógica de estados según rol
        estado_admin = "normal" if self.rol_actual == "admin" else "disabled"

        # -- Sección Productos --
        menu.add_command(label="➕ Nuevo Producto", command=self.abrir_ventana_nuevo, state=estado_admin)
        menu.add_command(label="✏️ Editar Seleccionado", command=self.abrir_ventana_editar, state=estado_admin)
        menu.add_separator()

        # -- Sección Reportes y Análisis --
        # CAMBIO: Bloqueado para usuario normal (solo admin)
        menu.add_command(label="📉 Ver Faltantes (Pedidos)", command=self.filtrar_para_pedir, state=estado_admin)

        menu.add_command(label="🔥 Ver Top Productos", command=self.ver_top_items_visual)
        menu.add_command(label="📊 Dashboard KPI", command=self.generar_dashboard_salud, state=estado_admin)
        menu.add_command(label="📷 Reporte: Faltan Fotos", command=self.exportar_items_sin_foto, state=estado_admin)
        menu.add_separator()

        # -- Sección Datos --
        menu.add_command(label="📥 Importar Excel", command=self.iniciar_importacion_thread, state=estado_admin)
        menu.add_command(label="📄 Generar Plantilla Excel", command=self.generar_plantilla_importacion,
                         state=estado_admin)
        menu.add_command(label="📸 Importar Carpeta Fotos", command=self.importar_fotos_carpeta, state=estado_admin)
        menu.add_command(label="☁️ Configurar Ubicación (Conf_Loc)", command=self.configurar_carpeta_nube,
                         state=estado_admin)
        menu.add_separator()

        # -- Sección Sistema --
        menu.add_command(label="👥 Gestión Usuarios", command=self.abrir_gestion_usuarios, state=estado_admin)
        menu.add_command(label="📋 Asignar Tareas", command=self.abrir_asignacion_tareas, state=estado_admin)
        menu.add_command(label="🛠️Formatear BD", command=self.abrir_herramientas_bd, state=estado_admin)

        # Bloqueo sistema
        txt_lock = "🔓 DESBLOQUEAR SISTEMA" if self.sistema_bloqueado else "🔒 BLOQUEAR SISTEMA"
        menu.add_command(label=txt_lock, command=self.toggle_bloqueo_sistema, state=estado_admin)

        try:
            x = self.btn_menu_general.winfo_rootx()
            y = self.btn_menu_general.winfo_rooty() + self.btn_menu_general.winfo_height()
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def actualizar_indicador_bloqueo(self):
        if self.sistema_bloqueado:
            self.lbl_status_lock.config(text="🔒 Sblock", fg="#ff5252")
        else:
            self.lbl_status_lock.config(text="", fg="#263238")

    # --- NUEVO: GESTIÓN DE NUBE AUTOMÁTICA ---
    def configurar_carpeta_nube(self):
        if self.rol_actual != 'admin':
            messagebox.showerror("Acceso Denegado", "Solo el administrador puede cambiar la ruta de guardado.")
            return

        con = self.conectar_bd()
        curr = con.execute("SELECT valor FROM configuracion WHERE clave='cloud_path'").fetchone()
        ruta_actual = curr[0] if curr else "No configurada"
        con.close()

        if messagebox.askyesno("Configurar Carpeta Compartida",
                               f"Ruta Actual: {ruta_actual}\n\n¿Seleccionar nueva carpeta para GUARDAR AUTOMÁTICAMENTE los conteos?"):
            folder = filedialog.askdirectory(title="Selecciona Carpeta Compartida (Red/Drive/Dropbox)")
            if folder:
                con = self.conectar_bd()
                con.execute("INSERT OR REPLACE INTO configuracion (clave, valor) VALUES ('cloud_path', ?)", (folder,))
                con.commit()
                con.close()
                messagebox.showinfo("Guardado", f"Los conteos se guardarán automáticamente en:\n{folder}")

    def verificar_carpeta_nube(self):
        try:
            con = self.conectar_bd()
            res = con.execute("SELECT valor FROM configuracion WHERE clave='cloud_path'").fetchone()
            con.close()

            if res and res[0]:
                ruta_nube = res[0]
                archivo_objetivo = os.path.join(ruta_nube, "ACTUALIZAR.xlsx")

                if os.path.exists(archivo_objetivo):
                    print("--> Archivo de nube detectado. Iniciando actualización...")
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    archivo_procesando = os.path.join(ruta_nube, f"PROCESANDO_{timestamp}.xlsx")

                    try:
                        os.rename(archivo_objetivo, archivo_procesando)
                        threading.Thread(target=self.proceso_importacion, args=(archivo_procesando, True),
                                         daemon=True).start()
                    except Exception as e:
                        print(f"Error al renombrar/acceder archivo nube: {e}")

        except Exception as e:
            print(f"Error monitor nube: {e}")

        self.root.after(10000, self.verificar_carpeta_nube)

    # --- GALERÍA DE FOTOS (SCROLL + ZOOM) ---
    def abrir_galeria_fotos(self):
        if not self.usuario_actual: return  # Bloqueo si no hay sesión

        win = tk.Toplevel(self.root)
        win.title("Galería por Categoría")
        win.geometry("950x650")
        self.animar_ventana(win)

        fr_top = tk.Frame(win, bg="#eceff1", pady=10)
        fr_top.pack(fill=tk.X)

        # Selector de Categoría Real
        tk.Label(fr_top, text="Categoría (BD):", bg="#eceff1", font=("bold", 10)).pack(side=tk.LEFT, padx=10)
        cb_cat = ttk.Combobox(fr_top, values=self.lista_categorias_cache, state="readonly", width=25)
        cb_cat.pack(side=tk.LEFT, padx=5)

        # CAMBIO: SE ELIMINÓ LA OPCIÓN DE ETIQUETA/ALIAS VISUAL

        fr_canvas = tk.Frame(win)
        fr_canvas.pack(fill=tk.BOTH, expand=True)

        canvas = tk.Canvas(fr_canvas, bg="white")
        vsb = tk.Scrollbar(fr_canvas, orient="vertical", command=canvas.yview)
        fr_grid = tk.Frame(canvas, bg="white")

        fr_grid.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=fr_grid, anchor="nw")
        canvas.configure(yscrollcommand=vsb.set)

        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        # SCROLL CON MOUSE
        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind_all("<MouseWheel>", _on_mousewheel)

        def on_close():
            canvas.unbind_all("<MouseWheel>")
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", on_close)

        self.fotos_galeria_refs = []

        def cargar_galeria(event=None):
            cat = cb_cat.get()
            if not cat: return

            # Limpiar grid
            for w in fr_grid.winfo_children(): w.destroy()
            self.fotos_galeria_refs.clear()

            con = self.conectar_bd()
            items = con.execute("SELECT item FROM inventario WHERE categoria=? ORDER BY item", (cat,)).fetchall()
            con.close()

            col = 0
            row = 0
            MAX_COLS = 5

            for (code,) in items:
                ruta = os.path.join(CARPETA_FOTOS, f"{code}.jpg")
                if os.path.exists(ruta):
                    try:
                        im = Image.open(ruta)
                        im.thumbnail((150, 150))
                        photo = ImageTk.PhotoImage(im)
                        self.fotos_galeria_refs.append(photo)

                        card = tk.Frame(fr_grid, bg="white", bd=1, relief="solid", padx=5, pady=5)
                        card.grid(row=row, column=col, padx=10, pady=10)

                        # ZOOM AL HACER CLIC
                        lbl_img = tk.Label(card, image=photo, bg="white")
                        lbl_img.pack()

                        # Bind para abrir zoom pasando el codigo 'c=code'
                        lbl_img.bind("<Button-1>", lambda e, c=code: self.abrir_visor_zoom(c))
                        lbl_img.bind("<Enter>", lambda e, l=lbl_img: l.config(cursor="hand2"))

                        tk.Label(card, text=code, font=("Arial", 10, "bold"), bg="white", fg="#0d47a1").pack()

                        col += 1
                        if col >= MAX_COLS:
                            col = 0
                            row += 1
                    except:
                        pass

            if not self.fotos_galeria_refs:
                tk.Label(fr_grid, text="No hay fotos en esta categoría", bg="white").pack(pady=20)

        cb_cat.bind("<<ComboboxSelected>>", cargar_galeria)

    # --- NUEVO: EXPORTAR ITEMS SIN FOTOS ---
    def exportar_items_sin_foto(self):
        con = self.conectar_bd()
        items = con.execute(
            "SELECT item, descripcion, categoria FROM inventario ORDER BY categoria ASC, item ASC").fetchall()
        con.close()

        faltantes = []
        for row in items:
            cod, desc, cat = row
            ruta_foto = os.path.join(CARPETA_FOTOS, f"{cod}.jpg")
            if not os.path.exists(ruta_foto):
                faltantes.append({'CODIGO': cod, 'DESCRIPCION': desc, 'CATEGORIA': cat})

        if not faltantes:
            messagebox.showinfo("Perfecto", "¡Todos los productos tienen foto!")
            return

        if messagebox.askyesno("Exportar", f"Se encontraron {len(faltantes)} productos sin foto.\n¿Generar Excel?"):
            f = filedialog.asksaveasfilename(defaultextension=".xlsx", initialfile="FALTAN_FOTOS.xlsx")
            if f:
                try:
                    df = pd.DataFrame(faltantes)
                    df.to_excel(f, index=False)
                    messagebox.showinfo("Hecho", "Lista exportada.")
                except Exception as e:
                    messagebox.showerror("Error", str(e))

    # --- PESTAÑA GESTION ---
    def construir_tab_gestion(self):
        fr_filter = tk.Frame(self.tab_gestion, bg="white", pady=5, padx=10)
        fr_filter.pack(fill=tk.X)
        tk.Label(fr_filter, text="🔍 Buscar:", bg="white", font=("bold", 10)).pack(side=tk.LEFT)
        self.entry_buscar = tk.Entry(fr_filter, width=25, font=("Arial", 11), bd=1, relief="solid")
        self.entry_buscar.pack(side=tk.LEFT, padx=5)
        self.entry_buscar.bind("<KeyRelease>", self.buscar_producto)
        self.entry_buscar.bind("<Down>", lambda e: self.ir_a_tabla())
        self.entry_buscar.bind("<Return>", lambda e: self.ir_a_tabla())

        # COLOR DEL BOTÓN REFRESCAR (Morado)
        self.btn_refresh = tk.Button(fr_filter, text="🔄 REFRESCAR (F5)", command=self.refrescar_todo,
                                     bg="#7e57c2", fg="white", bd=1, activebackground="#5e35b1",
                                     activeforeground="white")
        self.btn_refresh.pack(side=tk.LEFT, padx=10)

        self.btn_toggle = tk.Button(fr_filter, text="👁️ VER DETALLES", bg="#546e7a", fg="white",
                                    command=self.toggle_panel_detalles)
        self.btn_toggle.pack(side=tk.RIGHT, padx=5)

        self.lbl_data_date = tk.Label(fr_filter, text="Datos: --/--", bg="white", fg="#607d8b",
                                      font=("Arial", 9, "bold"))
        self.lbl_data_date.pack(side=tk.RIGHT, padx=10)

        self.paned = tk.PanedWindow(self.tab_gestion, orient=tk.HORIZONTAL, bg="#cfd8dc")
        self.paned.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        fr_izq = tk.Frame(self.paned, bg="white")
        self.paned.add(fr_izq, minsize=500, stretch="always")

        cols = ("item", "desc", "cat", "loc", "stock", "unidad", "min", "max", "precio", "estado")
        self.tree = ttk.Treeview(fr_izq, columns=cols, show="headings", selectmode="extended")
        vsb = ttk.Scrollbar(fr_izq, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(fr_izq, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        hsb.pack(side=tk.BOTTOM, fill=tk.X)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        headers = ["CÓDIGO", "DESCRIPCIÓN", "CATEGORÍA", "UBICACIÓN", "STOCK", "U.M.", "MÍN", "MÁX", "PRECIO ($)",
                   "ESTADO"]
        widths = [90, 250, 90, 80, 60, 40, 50, 50, 70, 90]
        for c, h, w in zip(cols, headers, widths):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="center")
        self.tree.column("desc", anchor="w")

        self.tree.bind("<<TreeviewSelect>>", self.mostrar_detalle)
        self.tree.bind("<Motion>", self.al_mover_mouse_tabla)
        self.tree.bind("<Leave>", self.al_salir_mouse_tabla)
        self.tree.bind("<Button-3>", self.menu_tabla)
        self.tree.bind("<Return>", lambda e: self.toggle_panel_detalles())

        self.tree.tag_configure("CRITICO", background="#263238", foreground="#ff5252")
        self.tree.tag_configure("PEDIR", background="#ffcdd2", foreground="black")
        self.tree.tag_configure("OK", background="white", foreground="#2e7d32")
        self.tree.tag_configure("HOVER", background="#e1f5fe")

        self.fr_der = tk.Frame(self.paned, bg="#eceff1", bd=2, relief="raised")
        self.construir_panel_derecho()

    def ir_a_tabla(self):
        self.tree.focus_set()
        children = self.tree.get_children()
        if children:
            self.tree.selection_set(children[0])
            self.tree.focus(children[0])
            self.tree.see(children[0])

    def construir_panel_derecho(self):
        tk.Label(self.fr_der, text="FICHA TÉCNICA", bg="#eceff1", font=("bold", 12)).pack(pady=10)
        self.lbl_img = tk.Label(self.fr_der, text="[FOTO]", bg="#cfd8dc", width=40, height=15)
        self.lbl_img.pack(pady=5, padx=10)

        self.lbl_img.bind("<Button-1>", lambda e: self.abrir_visor_zoom(self.var_item.get()))
        self.lbl_img.bind("<Enter>", lambda e: self.lbl_img.config(cursor="hand2"))
        tk.Button(self.fr_der, text="📷 CAMBIAR FOTO INDIVIDUAL", bg="#607d8b", fg="white",
                  command=self.subir_foto_manual).pack(fill=tk.X, padx=20)

        self.lbl_det_item = tk.Label(self.fr_der, text="---", font=("Arial Black", 18), bg="#eceff1", fg="#1a237e")
        self.lbl_det_item.pack(pady=(15, 5))
        self.lbl_det_desc = tk.Label(self.fr_der, text="Selecciona un producto", wraplength=280, bg="#eceff1",
                                     font=("Arial", 11))
        self.lbl_det_desc.pack(pady=5)
        self.lbl_det_stock = tk.Label(self.fr_der, text="STOCK: -", font=("Arial Black", 14), bg="#eceff1", fg="red")
        self.lbl_det_stock.pack(pady=10)

        # LABEL FECHA ACTUALIZACION
        self.lbl_det_updated = tk.Label(self.fr_der, text="Actualizado: -", bg="#eceff1", fg="gray")
        self.lbl_det_updated.pack(pady=2)

    def toggle_panel_detalles(self):
        if self.panel_detalles_visible:
            self.paned.forget(self.fr_der)
            self.btn_toggle.config(text="👁️ VER DETALLES", bg="#546e7a")
            self.panel_detalles_visible = False
        else:
            self.paned.add(self.fr_der, minsize=350)
            self.btn_toggle.config(text="🙈 OCULTAR", bg="#78909c")
            self.panel_detalles_visible = True
            self.mostrar_detalle(None)

    # --- PESTAÑA: PRESTAMOS Y MOVIMIENTOS ---
    def construir_tab_movimientos(self):
        fr_kardex = tk.Frame(self.tab_movimientos, padx=10, pady=10, bg="#f5f5f5")
        fr_kardex.pack(fill=tk.BOTH, expand=True)

        fr_accion = tk.LabelFrame(fr_kardex, text="Registrar Movimiento / Préstamo", bg="white", padx=10, pady=10)
        fr_accion.pack(fill=tk.X, pady=(0, 10))

        # Fila 0
        tk.Label(fr_accion, text="Usuario Responsable:", bg="white").grid(row=0, column=0, sticky="w")
        self.cb_mov_usuario = ttk.Combobox(fr_accion, textvariable=self.var_mov_usuario, width=20)
        self.cb_mov_usuario.grid(row=0, column=1, padx=5, pady=5)

        def recargar_usuarios_mov():
            con = self.conectar_bd()
            us = [u[0] for u in con.execute("SELECT usuario FROM usuarios").fetchall()]
            con.close()
            self.cb_mov_usuario['values'] = us

        recargar_usuarios_mov()

        tk.Button(fr_accion, text="🔄", command=recargar_usuarios_mov, bd=0).grid(row=0, column=2)

        tk.Label(fr_accion, text="Tipo Movimiento:", bg="white").grid(row=0, column=3, sticky="w", padx=(20, 0))
        ttk.Combobox(fr_accion, textvariable=self.var_mov_tipo, values=["PRESTAMO", "DEVOLUCION", "INGRESO", "BAJA"],
                     state="readonly").grid(row=0, column=4, padx=5)

        # Fila 1
        tk.Label(fr_accion, text="Código Item:", bg="white").grid(row=1, column=0, sticky="w")
        entry_item_mov = tk.Entry(fr_accion, width=20, bg="#e3f2fd")
        entry_item_mov.grid(row=1, column=1, padx=5, pady=5)

        def usar_seleccionado():
            entry_item_mov.delete(0, tk.END)
            entry_item_mov.insert(0, self.var_item.get())

        tk.Button(fr_accion, text="📋 Usar Sel.", command=usar_seleccionado, bg="#cfd8dc").grid(row=1, column=2)

        tk.Label(fr_accion, text="Cantidad:", bg="white").grid(row=1, column=3, sticky="w", padx=(20, 0))
        tk.Entry(fr_accion, textvariable=self.var_mov_cantidad, width=10).grid(row=1, column=4, padx=5)

        # Fila 2 - Comentario
        tk.Label(fr_accion, text="Comentario:", bg="white").grid(row=2, column=0, sticky="w")
        entry_comentario = tk.Entry(fr_accion, textvariable=self.var_mov_comentario, width=50)
        entry_comentario.grid(row=2, column=1, columnspan=4, padx=5, pady=5, sticky="we")

        def ejecutar_movimiento():
            if self.rol_actual != 'admin':
                messagebox.showerror("Error", "Solo ADMIN puede registrar movimientos de stock.")
                return

            usr = self.var_mov_usuario.get()
            tipo = self.var_mov_tipo.get()
            cod = entry_item_mov.get().strip().upper()
            cant = self.var_mov_cantidad.get()
            coment = self.var_mov_comentario.get()

            if not usr or not cod or cant <= 0:
                messagebox.showwarning("Faltan datos", "Verifique usuario, código y cantidad.")
                return

            con = self.conectar_bd()
            cur = con.cursor()

            prod = cur.execute("SELECT descripcion, on_hand FROM inventario WHERE item=?", (cod,)).fetchone()
            if not prod:
                messagebox.showerror("Error", "Producto no existe.")
                con.close()
                return

            desc, stock_actual = prod[0], prod[1]
            nuevo_stock = stock_actual

            if tipo == "PRESTAMO" or tipo == "BAJA":
                if stock_actual < cant:
                    messagebox.showerror("Stock Insuficiente", f"Solo hay {stock_actual} disponibles.")
                    con.close()
                    return
                nuevo_stock -= cant
            elif tipo == "DEVOLUCION" or tipo == "INGRESO":
                nuevo_stock += cant

            cur.execute("UPDATE inventario SET on_hand=? WHERE item=?", (nuevo_stock, cod))

            fecha = datetime.now().strftime("%Y-%m-%d")
            hora = datetime.now().strftime("%H:%M:%S")
            cur.execute("""INSERT INTO movimientos
                           (fecha, hora, item, descripcion, usuario_responsable, tipo_movimiento, cantidad,
                            stock_resultante, comentarios)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (fecha, hora, cod, desc, usr, tipo, cant, nuevo_stock, coment))
            con.commit()
            con.close()

            messagebox.showinfo("Éxito", f"Movimiento Registrado.\nNuevo Stock: {nuevo_stock}")
            entry_item_mov.delete(0, tk.END)
            self.var_mov_cantidad.set(1)
            self.var_mov_comentario.set("")
            cargar_historial_movimientos()
            self.refrescar_todo()

        tk.Button(fr_accion, text="✅ REGISTRAR MOVIMIENTO", bg="#0277bd", fg="white", font=("bold", 10),
                  command=ejecutar_movimiento).grid(row=3, column=0, columnspan=5, pady=10, sticky="we")

        tk.Label(fr_kardex, text="Historial de Movimientos (Últimos 50)", bg="#f5f5f5", font=("bold", 10)).pack(
            anchor="w")

        tree_mov = ttk.Treeview(fr_kardex,
                                columns=("id", "fecha", "hora", "item", "desc", "usr", "tipo", "cant", "res", "com"),
                                show="headings", height=15)
        tree_mov.pack(fill=tk.BOTH, expand=True)

        headers_mov = ["ID", "FECHA", "HORA", "ITEM", "DESCRIPCIÓN", "RESPONSABLE", "TIPO", "CANT", "STOCK", "NOTA"]
        col_ids = ("id", "fecha", "hora", "item", "desc", "usr", "tipo", "cant", "res", "com")

        for c, h in zip(col_ids, headers_mov):
            tree_mov.heading(c, text=h)
            tree_mov.column(c, width=80, anchor="center")

        tree_mov.column("desc", width=150)
        tree_mov.column("com", width=150)

        tree_mov.tag_configure("PRESTAMO", background="#ffcdd2")
        tree_mov.tag_configure("DEVOLUCION", background="#c8e6c9")
        tree_mov.tag_configure("INGRESO", background="#bbdefb")
        tree_mov.tag_configure("BAJA", background="#cfd8dc")

        def cargar_historial_movimientos():
            for i in tree_mov.get_children(): tree_mov.delete(i)
            con = self.conectar_bd()
            rows = con.execute(
                "SELECT id, fecha, hora, item, descripcion, usuario_responsable, tipo_movimiento, cantidad, stock_resultante, comentarios FROM movimientos ORDER BY id DESC LIMIT 50").fetchall()
            con.close()
            for r in rows:
                tag = r[6]
                tree_mov.insert("", "end", values=r, tags=(tag,))

        tk.Button(fr_kardex, text="🔄 Actualizar Historial", command=cargar_historial_movimientos).pack(pady=5)
        cargar_historial_movimientos()

    # --- SELECTOR DE CATEGORIAS ---
    def abrir_selector_categorias(self):
        if not self.lista_categorias_cache:
            messagebox.showinfo("Vacio", "No hay categorías cargadas.")
            return

        win = tk.Toplevel(self.root)
        win.title("Seleccionar Categorías")
        self.animar_ventana(win)
        win.grab_set()

        tk.Label(win, text="Marca las categorías que deseas ver:", font=("bold", 10)).pack(pady=5)

        canvas = tk.Canvas(win)
        sb = tk.Scrollbar(win, orient="vertical", command=canvas.yview)
        fr_grid = tk.Frame(canvas)

        fr_grid.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=fr_grid, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)

        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        COLUMNAS = 4

        fr_btns = tk.Frame(fr_grid)
        fr_btns.grid(row=0, column=0, columnspan=COLUMNAS, pady=5)

        def marcar_todas(estado):
            for var in self.cat_vars.values():
                var.set(estado)
            self.buscar_producto()

        tk.Button(fr_btns, text="Marcar Todas", command=lambda: marcar_todas(True), bg="#c8e6c9").pack(side=tk.LEFT,
                                                                                                       padx=5)
        tk.Button(fr_btns, text="Desmarcar Todas", command=lambda: marcar_todas(False), bg="#ffcdd2").pack(side=tk.LEFT,
                                                                                                           padx=5)

        idx = 0
        # self.lista_categorias_cache YA ESTÁ ORDENADA EN refrescar_todo (A-Z)
        for cat in self.lista_categorias_cache:
            if cat not in self.cat_vars:
                self.cat_vars[cat] = tk.BooleanVar(value=False)

            chk = tk.Checkbutton(fr_grid, text=f"【 {cat} 】", variable=self.cat_vars[cat],
                                 command=self.buscar_producto, anchor="w")

            row = (idx // COLUMNAS) + 1
            col = idx % COLUMNAS
            chk.grid(row=row, column=col, sticky="w", padx=5, pady=2)
            idx += 1

        win.geometry(f"{COLUMNAS * 160}x400")

    # --- AUDITORIA ---
    def construir_tab_conteo(self):
        fr_info = tk.LabelFrame(self.tab_conteo, text="Datos de Auditoría", bg="#eceff1", padx=10, pady=5)
        fr_info.pack(fill=tk.X, padx=10, pady=5)

        tk.Label(fr_info, text="Encargado:", bg="#eceff1").pack(side=tk.LEFT)
        tk.Entry(fr_info, textvariable=self.var_auditor_name, state="readonly", width=20).pack(side=tk.LEFT, padx=5)
        tk.Label(fr_info, text="Fecha:", bg="#eceff1").pack(side=tk.LEFT)
        tk.Entry(fr_info, textvariable=self.var_audit_date, width=12).pack(side=tk.LEFT, padx=5)

        self.btn_lock_sys = tk.Button(fr_info, text="🔒 BLOQUEAR SISTEMA", bg="red", fg="white", font=("bold", 9),
                                      command=self.toggle_bloqueo_sistema)
        # Lo ocultamos porque ahora está en el menú, pero lo dejamos definido por si acaso
        # self.btn_lock_sys.pack(side=tk.RIGHT, padx=10)

        fr_top = tk.Frame(self.tab_conteo, bg="#eceff1", padx=10, pady=10)
        fr_top.pack(fill=tk.X)
        tk.Label(fr_top, text="Categoría Asignada:", bg="#eceff1").pack(side=tk.LEFT)
        self.combo_cat_conteo = ttk.Combobox(fr_top, state="readonly", width=20)
        self.combo_cat_conteo.pack(side=tk.LEFT, padx=5)
        tk.Button(fr_top, text="▶ INICIAR CONTEO", bg="#0277bd", fg="white", command=self.iniciar_sesion_conteo).pack(
            side=tk.LEFT, padx=5)

        # EXT DATA - HABILITADO PARA TODOS - GUARDA AUTOMÁTICO EN RUTA COMPARTIDA
        self.btn_ext_data = tk.Button(fr_top, text="📤 EXT. DATA (Auto-Save)", bg="#7cb342", fg="white",
                                      command=self.exportar_conteo_automatico)
        self.btn_ext_data.pack(side=tk.LEFT, padx=5)

        # IMP DATA - BLOQUEADO PARA NO ADMIN (SE GESTIONA EN LOGIN)
        self.btn_imp_data = tk.Button(fr_top, text="📥 IMP. DATA", bg="#558b2f", fg="white",
                                      command=self.importar_conteo_portable)
        self.btn_imp_data.pack(side=tk.LEFT, padx=5)

        # SE BORRÓ EL BOTON FINALIZAR Y GUARDAR

        self.btn_guardar_ajuste = tk.Button(fr_top, text="💾 GUARDAR AJUSTES", bg="#c62828", fg="white",
                                            state="disabled", command=self.guardar_ajuste_inventario)
        self.btn_guardar_ajuste.pack(side=tk.RIGHT, padx=5)

        fr_scan = tk.Frame(self.tab_conteo, bg="white", bd=1, relief="solid", padx=20, pady=10)
        fr_scan.pack(pady=10)
        tk.Label(fr_scan, text="CÓDIGO:", font=("bold", 12), bg="white").pack(side=tk.LEFT)
        self.entry_scanner = tk.Entry(fr_scan, font=("Arial", 14), width=15, bg="#fffde7")
        self.entry_scanner.pack(side=tk.LEFT, padx=10)
        self.entry_scanner.bind("<Return>", self.auditoria_foco_cantidad)
        tk.Label(fr_scan, text="CANT:", font=("bold", 12), bg="white").pack(side=tk.LEFT)
        self.entry_audit_qty = tk.Entry(fr_scan, textvariable=self.var_qty_scan, font=("Arial", 14), width=5,
                                        justify="center")
        self.entry_audit_qty.pack(side=tk.LEFT, padx=10)
        self.entry_audit_qty.bind("<Return>", self.auditoria_ciclo_completado)

        self.lbl_feedback = tk.Label(fr_scan, text="...", font=("bold", 12), fg="gray", bg="white")
        self.lbl_feedback.pack(side=tk.LEFT, padx=20)
        self.lbl_faltantes = tk.Label(fr_scan, text="", bg="white")
        self.lbl_faltantes.pack(side=tk.RIGHT)

        fr_tree = tk.Frame(self.tab_conteo)
        fr_tree.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.tree_audit = ttk.Treeview(fr_tree, columns=("item", "desc", "sis", "fis", "dif", "estado"),
                                       show="headings")
        vsb = ttk.Scrollbar(fr_tree, command=self.tree_audit.yview)
        self.tree_audit.configure(yscroll=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree_audit.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        headers = ["CÓDIGO", "DESCRIPCIÓN", "SISTEMA", "FÍSICO", "DIFERENCIA", "ESTADO"]
        for c, h in zip(("item", "desc", "sis", "fis", "dif", "estado"), headers):
            self.tree_audit.heading(c, text=h)
            self.tree_audit.column(c, anchor="center")
        self.tree_audit.column("desc", width=300, anchor="w")

        self.tree_audit.tag_configure("MATCH", background="#c8e6c9")
        self.tree_audit.tag_configure("MISSING", background="#ffcdd2")
        self.tree_audit.tag_configure("SURPLUS", background="#ffe0b2")
        self.tree_audit.tag_configure("SCANNED", background="#e3f2fd")

        self.tree_audit.bind("<Double-1>", self.editar_conteo_click)

    # --- LOGICA DE BLOQUEO DE SISTEMA ---
    def toggle_bloqueo_sistema(self):
        if self.rol_actual != 'admin': return

        con = self.conectar_bd()
        if self.sistema_bloqueado:
            # Desbloquear
            con.execute("UPDATE configuracion SET valor='0' WHERE clave='audit_lock'")
            self.sistema_bloqueado = False
            self.btn_lock_sys.config(text="🔒 BLOQUEAR SISTEMA", bg="red")
            messagebox.showinfo("Sistema", "Inventario DESBLOQUEADO.\nLos usuarios ya pueden ver el stock.")
        else:
            # Bloquear
            con.execute("UPDATE configuracion SET valor='1' WHERE clave='audit_lock'")
            self.sistema_bloqueado = True
            self.btn_lock_sys.config(text="🔓 DESBLOQUEAR SISTEMA", bg="green")
            messagebox.showinfo("Sistema", "Inventario BLOQUEADO.\nEl stock está oculto para usuarios.")
        con.commit()
        con.close()
        self.actualizar_indicador_bloqueo()
        self.refrescar_todo()

    # --- FUNCIONES PORTABLES Y AUTO-SAVE ---
    def exportar_conteo_automatico(self):
        # 1. Validar que haya datos
        if not self.datos_conteo:
            messagebox.showwarning("Vacío", "No hay datos de auditoría activos para exportar.")
            return

        # 2. Obtener Ruta Compartida
        con = self.conectar_bd()
        res = con.execute("SELECT valor FROM configuracion WHERE clave='cloud_path'").fetchone()
        con.close()
        ruta_compartida = res[0] if res else ""

        # VALIDAR SI EXISTE LA RUTA
        if not ruta_compartida or not os.path.exists(ruta_compartida):
            messagebox.showerror("Error de Configuración",
                                 "La carpeta compartida NO está configurada o no es accesible.\n\nAvise al Administrador para que configure 'CONF_LOC'.")
            return

        # 3. Pedir Datos al Usuario
        contador = simpledialog.askstring("Contador", "Ingresa el NOMBRE de la persona que realizó el conteo:")
        if not contador: return

        # 4. Generar Nombre de Archivo Automático
        cat = self.combo_cat_conteo.get()
        if not cat: cat = "GENERAL"

        fecha = datetime.now().strftime("%Y-%m-%d")
        hora = datetime.now().strftime("%H%M")

        # Limpiar caracteres raros para el nombre del archivo
        cat_safe = "".join([c for c in cat if c.isalnum() or c in (' ', '_')]).strip()
        cont_safe = "".join([c for c in contador if c.isalnum() or c in (' ', '_')]).strip()

        filename = f"CONTEO_{fecha}_{cat_safe}_{cont_safe}.xlsx"
        full_path = os.path.join(ruta_compartida, filename)

        # 5. Guardar el archivo
        try:
            data = []
            for item, info in self.datos_conteo.items():
                data.append({'ITEM': item, 'CANTIDAD_FISICA': info['fis']})

            df = pd.DataFrame(data)
            df.to_excel(full_path, index=False)
            messagebox.showinfo("Éxito",
                                f"✅ Archivo guardado AUTOMÁTICAMENTE en carpeta compartida.\n\nRuta: {full_path}")
        except Exception as e:
            messagebox.showerror("Error al guardar", f"No se pudo guardar en la carpeta compartida.\nError: {str(e)}")

    def importar_conteo_portable(self):
        if not self.datos_conteo:
            messagebox.showwarning("Alerta",
                                   "Primero debes INICIAR UNA SESIÓN DE CONTEO (botón azul) antes de importar datos.")
            return

        f = filedialog.askopenfilename(filetypes=[("Excel", "*.xlsx")], title="Seleccionar archivo portable")
        if not f: return

        try:
            df = pd.read_excel(f, dtype=str)
            df.columns = [c.upper().strip() for c in df.columns]

            if 'ITEM' not in df.columns or 'CANTIDAD_FISICA' not in df.columns:
                messagebox.showerror("Formato Incorrecto", "El Excel debe tener columnas: ITEM y CANTIDAD_FISICA")
                return

            cargados = 0
            ignorado = 0

            for index, row in df.iterrows():
                code = str(row['ITEM']).strip().upper()
                try:
                    qty = int(float(row['CANTIDAD_FISICA']))
                except:
                    qty = 0

                if code in self.datos_conteo:
                    self.datos_conteo[code]['fis'] = qty
                    sis = self.datos_conteo[code]['sis']
                    dif = qty - sis

                    tag = "MATCH" if dif == 0 else ("MISSING" if dif < 0 else "SURPLUS")
                    estado = "OK" if dif == 0 else "ERROR"

                    if self.rol_actual != 'admin':
                        tag = "SCANNED"
                        estado = "---"

                    self.tree_audit.item(code, values=(code, self.datos_conteo[code]['desc'], sis, qty, dif, estado),
                                         tags=(tag,))
                    cargados += 1
                else:
                    ignorado += 1

            self.actualizar_monitor_faltantes()
            messagebox.showinfo("Importación",
                                f"Datos cargados: {cargados}\nIgnorados (no están en esta categoría): {ignorado}")

        except Exception as e:
            messagebox.showerror("Error", str(e))

    # --- LOGICA CIEGA REAL ---
    def iniciar_sesion_conteo(self):
        cat = self.combo_cat_conteo.get()
        if not cat: return

        if self.rol_actual != 'admin':
            self.tree_audit["displaycolumns"] = ("item", "desc", "fis")
        else:
            self.tree_audit["displaycolumns"] = "#all"

        self.datos_conteo = {}
        for i in self.tree_audit.get_children(): self.tree_audit.delete(i)
        con = self.conectar_bd()
        for r in con.execute("SELECT item, descripcion, on_hand FROM inventario WHERE categoria=? ORDER BY item ASC",
                             (cat,)):
            self.datos_conteo[r[0]] = {'desc': r[1], 'sis': r[2], 'fis': 0}
            self.tree_audit.insert("", "end", iid=r[0], values=(r[0], r[1], r[2], 0, -r[2], "PEND"), tags=("PENDING",))
        con.close()
        self.actualizar_monitor_faltantes()
        self.entry_scanner.focus()
        self.btn_guardar_ajuste.config(state="normal" if self.rol_actual == "admin" else "disabled")

    def auditoria_ciclo_completado(self, e):
        code = self.entry_scanner.get().strip().upper()
        try:
            qty = int(self.var_qty_scan.get())
        except:
            return

        if code in self.datos_conteo:
            self.datos_conteo[code]['fis'] = qty
            dif = qty - self.datos_conteo[code]['sis']

            if self.rol_actual == 'admin':
                tag = "MATCH" if dif == 0 else ("MISSING" if dif < 0 else "SURPLUS")
                estado = "OK" if dif == 0 else "ERROR"
                msg = f"Diferencia: {dif}"
                color_msg = "red" if dif != 0 else "green"
            else:
                tag = "SCANNED"
                estado = "---"
                msg = "Cantidad Registrada"
                color_msg = "blue"

            self.tree_audit.item(code,
                                 values=(code, self.datos_conteo[code]['desc'], self.datos_conteo[code]['sis'], qty,
                                         dif, estado), tags=(tag,))

            all_items = self.tree_audit.get_children()
            try:
                idx = all_items.index(code)
                if idx < len(all_items) - 1:
                    next_id = all_items[idx + 1]
                    self.tree_audit.selection_set(next_id)
                    self.tree_audit.see(next_id)
            except:
                pass

            self.entry_scanner.delete(0, tk.END)
            self.var_qty_scan.set(1)
            self.entry_scanner.focus()
            self.lbl_feedback.config(text=msg, fg=color_msg)
            self.actualizar_monitor_faltantes()

    def actualizar_monitor_faltantes(self):
        pend = 0
        for item in self.tree_audit.get_children():
            if "PENDING" in self.tree_audit.item(item, "tags"):
                pend += 1
        self.lbl_faltantes.config(text=f"Pendientes: {pend}")

    def editar_conteo_click(self, e):
        iid = self.tree_audit.identify_row(e.y)
        if iid:
            curr = self.datos_conteo[iid]['fis']
            v = simpledialog.askinteger("Editar", f"Cantidad Real {iid}:", initialvalue=curr)
            if v is not None:
                self.var_qty_scan.set(v)
                self.entry_scanner.delete(0, tk.END);
                self.entry_scanner.insert(0, iid)
                self.auditoria_ciclo_completado(None)

    def auditoria_foco_cantidad(self, e):
        code = self.entry_scanner.get().strip().upper()
        self.entry_scanner.delete(0, tk.END);
        self.entry_scanner.insert(0, code)
        if code in self.datos_conteo:
            self.lbl_feedback.config(text=self.datos_conteo[code]['desc'], fg="blue")
            self.entry_audit_qty.focus()
            self.entry_audit_qty.select_range(0, tk.END)
        else:
            self.lbl_feedback.config(text="NO EN LISTA", fg="red")

    def guardar_ajuste_inventario(self):
        if not messagebox.askyesno("Guardar", "Se modificará el stock real"): return
        con = self.conectar_bd()
        f = datetime.now().strftime("%Y-%m-%d")
        for k, v in self.datos_conteo.items():
            con.execute("UPDATE inventario SET on_hand=? WHERE item=?", (v['fis'], k))
            if v['fis'] != v['sis']:
                con.execute(
                    "INSERT INTO historial_diferencias (fecha, item, descripcion, sistema, fisico, diferencia) VALUES (?,?,?,?,?,?)",
                    (f, k, v['desc'], v['sis'], v['fis'], v['fis'] - v['sis']))
        con.commit()
        con.close()
        self.refrescar_todo()
        messagebox.showinfo("Listo", "Inventario actualizado")

    # --- HERRAMIENTAS BD ---
    def abrir_herramientas_bd(self):
        if self.rol_actual != 'admin': return
        win = tk.Toplevel(self.root)
        self.animar_ventana(win)
        win.title("Mantenimiento")
        win.geometry("400x300")
        tk.Label(win, text="HERRAMIENTAS", font=("bold", 12)).pack(pady=10)
        tk.Button(win, text="VERIFICAR INTEGRIDAD", command=self.verificar_salud_bd).pack(pady=5)
        tk.Button(win, text="FORMATEAR BASE DE DATOS", bg="red", fg="white", command=self.formatear_base_datos).pack(
            pady=20)

    def verificar_salud_bd(self):
        try:
            con = self.conectar_bd()
            res = con.execute("PRAGMA integrity_check").fetchone()[0]
            con.close()
            messagebox.showinfo("Estado", f"Integridad: {res}")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def formatear_base_datos(self):
        if messagebox.askyesno("PELIGRO", "Se borrará TODO. ¿Continuar?"):
            try:
                con = self.conectar_bd()
                con.execute("DELETE FROM inventario")
                con.execute("DELETE FROM historial_diferencias")
                con.execute("DELETE FROM usuarios WHERE usuario != 'admin'")
                con.execute("DELETE FROM movimientos")
                con.commit()
                con.close()
                messagebox.showinfo("Hecho", "Base de datos limpia.")
                self.refrescar_todo()
            except Exception as e:
                messagebox.showerror("Error", str(e))

    # --- ASIGNACION TAREAS (MODIFICADO) ---
    def abrir_asignacion_tareas(self):
        if self.rol_actual != 'admin': return
        win = tk.Toplevel(self.root)
        self.animar_ventana(win)
        win.title("Asignar Conteos")
        win.geometry("500x500")

        tk.Label(win, text="Asignar Categoría a Usuario", font=("bold", 12)).pack(pady=5)

        fr_sel = tk.Frame(win)
        fr_sel.pack(pady=5)

        tk.Label(fr_sel, text="Usuario:").pack(side=tk.LEFT)
        cb_u = ttk.Combobox(fr_sel, width=20)
        cb_u.pack(side=tk.LEFT, padx=5)

        con = self.conectar_bd()
        users = [r[0] for r in con.execute("SELECT usuario FROM usuarios").fetchall()]
        cb_u['values'] = users

        # LISTA MULTIPLE PARA CATEGORIAS
        tk.Label(win, text="Selecciona Categorías (Ctrl+Clic):").pack(pady=(10, 0))
        fr_list = tk.Frame(win)
        fr_list.pack(fill=tk.BOTH, expand=True, padx=20, pady=5)

        cats = [r[0] for r in
                con.execute("SELECT DISTINCT categoria FROM inventario ORDER BY categoria ASC").fetchall()]
        con.close()

        scrollbar = tk.Scrollbar(fr_list, orient="vertical")
        listbox = tk.Listbox(fr_list, selectmode=tk.MULTIPLE, yscrollcommand=scrollbar.set, height=8)
        scrollbar.config(command=listbox.yview)

        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        for c in cats:
            listbox.insert(tk.END, c)

        def asignar():
            u = cb_u.get()
            seleccion = [listbox.get(i) for i in listbox.curselection()]

            if u and seleccion:
                con = self.conectar_bd()
                for c in seleccion:
                    con.execute("INSERT INTO asignaciones (usuario, categoria) VALUES (?,?)", (u, c))
                con.commit()
                con.close()
                load_asign()
                messagebox.showinfo("Listo", f"Categorías asignadas a {u}")

        def limpiar_seleccion():
            listbox.selection_clear(0, tk.END)
            cb_u.set("")

        fr_btns = tk.Frame(win)
        fr_btns.pack(pady=5)

        # BOTON LIMPIAR (COLOR MORADO SOLICITADO)
        tk.Button(fr_btns, text="🧹 LIMPIAR", bg="#8e24aa", fg="white", command=limpiar_seleccion).pack(side=tk.LEFT,
                                                                                                       padx=5)
        tk.Button(fr_btns, text="➕ ASIGNAR SELECCIÓN", bg="green", fg="white", command=asignar).pack(side=tk.LEFT,
                                                                                                     padx=5)

        t = ttk.Treeview(win, columns=("u", "c"), show="headings", height=8)
        t.heading("u", text="Usuario");
        t.heading("c", text="Categoría")
        t.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        def load_asign():
            for i in t.get_children(): t.delete(i)
            con = self.conectar_bd()
            for r in con.execute("SELECT usuario, categoria FROM asignaciones ORDER BY categoria ASC"):
                t.insert("", "end", values=r)
            con.close()

        def borrar_asign(e):
            if not t.selection(): return
            if messagebox.askyesno("Borrar", "Quitar asignación?"):
                vals = t.item(t.selection()[0])['values']
                con = self.conectar_bd()
                con.execute("DELETE FROM asignaciones WHERE usuario=? AND categoria=?", (vals[0], vals[1]))
                con.commit()
                con.close()
                load_asign()

        t.bind("<Double-1>", borrar_asign)
        load_asign()

    # --- NUEVA: GENERAR PLANTILLA EXCEL ---
    def generar_plantilla_importacion(self):
        if self.rol_actual != 'admin': return
        save_path = filedialog.asksaveasfilename(defaultextension=".xlsx", initialfile="Plantilla_Inventario.xlsx")
        if not save_path: return

        data = {
            'ITEM': ['COD-001', 'COD-002', 'COD-003'],
            'DESCRIPCION': ['Ejemplo Producto A', 'Ejemplo Producto B', 'Ejemplo Producto C'],
            'CATEGORIA': ['HERRAMIENTAS', 'ELECTRICIDAD', 'PLOMERIA'],
            'LOCALIZACION': ['PASILLO-1', 'ESTANTE-B', 'BODEGA'],
            'MINIMO': [5, 10, 2],
            'MAXIMO': [50, 100, 20],
            'ON_HAND': [20, 5, 0],
            'PRECIO': [10.5, 200.0, 50.0],
            'UNIDAD': ['PZA', 'MTS', 'KG']
        }
        df = pd.DataFrame(data)

        try:
            with pd.ExcelWriter(save_path, engine='xlsxwriter') as writer:
                df.to_excel(writer, index=False, sheet_name='Plantilla')
                ws = writer.sheets['Plantilla']
                ws.set_column('A:H', 15)
            messagebox.showinfo("Listo", "Plantilla generada. Llénala y usa el botón 'Importar'.")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    # --- LÓGICA IMPORTACIÓN MEJORADA ---
    def iniciar_importacion_thread(self):
        if self.rol_actual != 'admin':
            messagebox.showerror("Permiso Denegado", "Solo el administrador puede importar datos.")
            return
        filepath = filedialog.askopenfilename(filetypes=[("Excel", "*.xlsx")])
        if not filepath: return
        self.win_progreso = tk.Toplevel(self.root)
        self.win_progreso.title("Cargando...")
        self.win_progreso.geometry("300x120")
        self.animar_ventana(self.win_progreso)
        tk.Label(self.win_progreso, text="Leyendo Excel y Analizando...").pack(pady=10)
        self.pb = ttk.Progressbar(self.win_progreso, mode='indeterminate')
        self.pb.pack(fill=tk.X, padx=20)
        self.pb.start(10)
        threading.Thread(target=self.proceso_importacion, args=(filepath,), daemon=True).start()

    def proceso_importacion(self, filepath, silent_mode=False):
        try:
            df = pd.read_excel(filepath, dtype=str, engine='openpyxl')
            df.columns = [str(c).strip().lower() for c in df.columns]

            con = self.conectar_bd()
            cur = con.cursor()

            items_en_bd_antes = set(row[0] for row in cur.execute("SELECT item FROM inventario").fetchall())
            items_en_excel = set()

            exitos = 0
            errores = 0

            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")

            for index, row in df.iterrows():
                try:
                    item = ""
                    if 'item' in df.columns:
                        item = str(row['item'])
                    elif 'codigo' in df.columns:
                        item = str(row['codigo'])
                    else:
                        item = str(row.iloc[0])

                    if not item or item.lower() == 'nan': continue
                    item = item.upper().strip()
                    items_en_excel.add(item)

                    desc = ""
                    if 'descripcion' in df.columns:
                        desc = str(row['descripcion'])
                    elif 'desc' in df.columns:
                        desc = str(row['desc'])
                    else:
                        desc = str(row.iloc[1]) if len(row) > 1 else "Sin Desc"

                    cat = "GENERAL"
                    if 'categoria' in df.columns:
                        cat = str(row['categoria'])
                    elif 'cat' in df.columns:
                        cat = str(row['cat'])
                    else:
                        cat = str(row.iloc[2]) if len(row) > 2 else "GENERAL"

                    loc = "PISO"
                    if 'localizacion' in df.columns:
                        loc = str(row['localizacion'])
                    elif 'ubicacion' in df.columns:
                        loc = str(row['ubicacion'])
                    else:
                        loc = str(row.iloc[3]) if len(row) > 3 else "PISO"

                    unidad = "PZA"
                    if 'unidad' in df.columns:
                        unidad = str(row['unidad']).upper()
                    elif 'uom' in df.columns:
                        unidad = str(row['uom']).upper()

                    def safe_int(val):
                        try:
                            return int(float(str(val).replace(',', '')))
                        except:
                            return 0

                    def safe_float(val):
                        try:
                            return float(str(val).replace(',', ''))
                        except:
                            return 0.0

                    mini = 0
                    maxi = 0
                    stock = 0
                    precio = 0.0

                    if 'minimo' in df.columns:
                        mini = safe_int(row['minimo'])
                    elif len(row) > 4:
                        mini = safe_int(row.iloc[4])

                    if 'maximo' in df.columns:
                        maxi = safe_int(row['maximo'])
                    elif len(row) > 5:
                        maxi = safe_int(row.iloc[5])

                    if 'on_hand' in df.columns:
                        stock = safe_int(row['on_hand'])
                    elif 'stock' in df.columns:
                        stock = safe_int(row['stock'])
                    elif len(row) > 6:
                        stock = safe_int(row.iloc[6])

                    if 'precio' in df.columns: precio = safe_float(row['precio'])

                    cur.execute("""INSERT OR REPLACE INTO inventario 
                                   (item, descripcion, categoria, localizacion, minimo, maximo, on_hand, precio, unidad, last_updated) 
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (item, desc, cat.upper().strip(), loc.upper().strip(), mini, maxi, stock, precio,
                                 unidad, timestamp))

                    exitos += 1

                except Exception as e_row:
                    errores += 1
                    continue

            con.commit()
            items_no_actualizados = list(items_en_bd_antes - items_en_excel)
            items_nuevos = list(items_en_excel - items_en_bd_antes)
            con.close()

            def mostrar_reporte_final():
                if hasattr(self, 'pb'): self.pb.stop()
                if hasattr(self, 'win_progreso'): self.win_progreso.destroy()

                if not silent_mode:
                    vent_rep = tk.Toplevel(self.root)
                    vent_rep.title("Resultados de Importación")
                    vent_rep.geometry("600x500")
                    txt = tk.Text(vent_rep, font=("Consolas", 10))
                    txt.pack(fill=tk.BOTH, expand=True)
                    msg = f"✅ Éxitos: {exitos} | ⚠️ Errores: {errores} | 🆕 Nuevos: {len(items_nuevos)}\n"
                    msg += f"📉 No Actualizados: {len(items_no_actualizados)}\n\n"
                    for i in sorted(items_nuevos): msg += f"+ NUEVO: {i}\n"
                    txt.insert(tk.END, msg)
                else:
                    # Notificacion discreta en auto-update
                    print(f"Auto-Update completado. {exitos} items procesados.")

                self.refrescar_todo()

            self.root.after(0, mostrar_reporte_final)

        except Exception as e:
            if not silent_mode:
                self.root.after(0, lambda: [self.pb.stop(), self.win_progreso.destroy(),
                                            messagebox.showerror("Error General", str(e))])
            else:
                print(f"Error en auto-update: {e}")

    def importar_fotos_carpeta(self):
        if self.rol_actual != 'admin': return
        folder = filedialog.askdirectory()
        if not folder: return
        count = 0
        for f in os.listdir(folder):
            if f.lower().endswith(('.jpg', '.png', '.jpeg')):
                try:
                    src = os.path.join(folder, f)
                    name_id = os.path.splitext(f)[0].upper()
                    dst = os.path.join(CARPETA_FOTOS, f"{name_id}.jpg")
                    with Image.open(src) as img:
                        img = img.convert('RGB')
                        img.thumbnail((500, 500))
                        img.save(dst, "JPEG", quality=80)
                    count += 1
                except:
                    pass
        messagebox.showinfo("Importación Fotos", f"Se procesaron {count} imágenes.")

    # --- BÚSQUEDA Y FILTRADO AVANZADO ---
    def buscar_producto(self, event=None):
        for r in self.tree.get_children(): self.tree.delete(r)
        con = self.conectar_bd()
        term = self.entry_buscar.get().strip().upper()

        sql = "SELECT item, descripcion, categoria, localizacion, minimo, maximo, on_hand, precio, unidad FROM inventario WHERE (item LIKE ? OR descripcion LIKE ?) "
        p = [f"%{term}%", f"%{term}%"]

        seleccionadas = [cat for cat, var in self.cat_vars.items() if var.get()]

        if seleccionadas:
            placeholders = ','.join('?' for _ in seleccionadas)
            sql += f" AND categoria IN ({placeholders})"
            p.extend(seleccionadas)

        # ORDENAR RESULTADOS TAMBIÉN
        cur = con.execute(sql + " ORDER BY categoria ASC, item ASC LIMIT 100", p)
        for r in cur:
            st = "OK"
            tag = "OK"

            stock_val = r[6]

            # --- LÓGICA DE PERMISOS PARA VER STOCK ---
            ver_stock = False
            if self.rol_actual == 'admin':
                ver_stock = True
            elif 'VER_STOCK' in self.permisos_actuales and not self.sistema_bloqueado:
                ver_stock = True

            if not ver_stock:
                stock_val = "🔒"
                st = "---"
                tag = "HOVER"
            else:
                if r[6] == 0:
                    tag = "CRITICO";
                    st = "AGOTADO"
                elif r[6] <= r[4]:
                    tag = "PEDIR";
                    st = "PEDIR"

            # r[8] es unidad
            self.tree.insert("", "end", iid=r[0],
                             values=(r[0], r[1], r[2], r[3], stock_val, r[8], r[4], r[5], f"${r[7]}", st),
                             tags=(tag,))

        if self.rol_actual != 'admin':
            self.tree["displaycolumns"] = ("item", "desc", "cat", "loc", "stock", "unidad", "precio", "estado")
        else:
            self.tree["displaycolumns"] = ("item", "desc", "cat", "loc", "stock", "unidad", "min", "max", "precio",
                                           "estado")

        con.close()

    def seleccionar_primero_tabla(self):
        if self.tree.get_children():
            self.tree.selection_set(self.tree.get_children()[0])
            self.tree.focus(self.tree.get_children()[0])

    def mostrar_detalle(self, event):
        sel = self.tree.selection()
        if not sel: return
        iid = self.tree.item(sel[0])['values'][0]
        self.incrementar_popularidad(iid)

        if not self.panel_detalles_visible: return

        con = self.conectar_bd()
        r = con.execute("SELECT * FROM inventario WHERE item=?", (iid,)).fetchone()
        con.close()
        if r:
            self.var_scan_gest_code.set(r[0])
            self.var_item.set(r[0])
            self.lbl_det_item.config(text=r[0])
            self.lbl_det_desc.config(text=r[1])

            # Lógica permisos detalle
            ver_stock = False
            if self.rol_actual == 'admin':
                ver_stock = True
            elif 'VER_STOCK' in self.permisos_actuales and not self.sistema_bloqueado:
                ver_stock = True

            if not ver_stock:
                self.lbl_det_stock.config(text="STOCK: 🔒", fg="gray")
            else:
                self.lbl_det_stock.config(text=f"STOCK: {r[6]}", fg="red")

            # MOSTRAR FECHA ACTUALIZACION
            # last_updated esta en indice 9 (si existe)
            try:
                upd_txt = r[9] if r[9] else "N/A"
            except:
                upd_txt = "N/A"
            self.lbl_det_updated.config(text=f"Última act: {upd_txt}")

            p = os.path.join(CARPETA_FOTOS, f"{r[0]}.jpg")
            if os.path.exists(p):
                # --- CORRECCIÓN GARBAGE COLLECTION ---
                im = Image.open(p)
                im.thumbnail((300, 300))
                photo = ImageTk.PhotoImage(im)
                self.lbl_img.config(image=photo, text="")
                self.lbl_img.image = photo  # Mantener referencia!
            else:
                self.lbl_img.config(image="", text="SIN FOTO")

    def subir_foto_manual(self):
        if self.rol_actual != 'admin': return
        sel = self.tree.selection()
        if not sel: return
        iid = str(self.tree.item(sel[0])['values'][0])
        path = filedialog.askopenfilename(filetypes=[("Img", "*.jpg")])
        if path:
            dest = os.path.join(CARPETA_FOTOS, f"{iid}.jpg")
            Image.open(path).convert('RGB').save(dest, "JPEG")
            self.mostrar_detalle(None)

    # --- EXCEL AVANZADO (PEDIDOS Y FORMULAS) ---
    def filtrar_para_pedir(self):
        for r in self.tree.get_children(): self.tree.delete(r)
        con = self.conectar_bd()
        rows = con.execute(
            "SELECT item, descripcion, categoria, localizacion, minimo, maximo, on_hand, precio FROM inventario WHERE on_hand <= minimo ORDER BY categoria ASC, item ASC").fetchall()

        for r in rows:
            self.tree.insert("", "end", values=(r[0], r[1], r[2], r[3], r[6], r[4], r[5], r[7], "PEDIR"),
                             tags=("PEDIR",))
        con.close()

        if messagebox.askyesno("Exportar", "¿Generar Excel Avanzado con Gráfica?"):
            f = filedialog.asksaveasfilename(defaultextension=".xlsx", initialfile="Pedido_Sugerido_Avanzado.xlsx")
            if f:
                try:
                    df = pd.DataFrame(rows, columns=['COD', 'DESC', 'CAT', 'UBIC', 'MIN', 'MAX', 'STOCK', 'PRECIO'])
                    with pd.ExcelWriter(f, engine='xlsxwriter') as writer:
                        wb = writer.book
                        ws = writer.sheets.get('PEDIDO') or wb.add_worksheet('PEDIDO')

                        fmt_header = wb.add_format(
                            {'bold': True, 'bg_color': '#263238', 'font_color': 'white', 'border': 1})

                        fmt_rojo = wb.add_format({'bg_color': '#FFCDD2', 'font_color': '#B71C1C'})
                        fmt_naranja = wb.add_format({'bg_color': '#FFE0B2', 'font_color': '#E65100'})
                        fmt_amarillo = wb.add_format({'bg_color': '#FFF9C4', 'font_color': '#F57F17'})

                        headers = ['COD', 'DESC', 'CAT', 'UBIC', 'MIN', 'MAX', 'STOCK', 'PRECIO', 'A_PEDIR', 'ESTADO']
                        for col_num, val in enumerate(headers):
                            ws.write(0, col_num, val, fmt_header)

                        for i, row in df.iterrows():
                            row_idx = i + 1
                            ws.write(row_idx, 0, row['COD'])
                            ws.write(row_idx, 1, row['DESC'])
                            ws.write(row_idx, 2, row['CAT'])
                            ws.write(row_idx, 3, row['UBIC'])
                            ws.write(row_idx, 4, row['MIN'])
                            ws.write(row_idx, 5, row['MAX'])
                            ws.write(row_idx, 6, row['STOCK'])
                            ws.write(row_idx, 7, row['PRECIO'])

                            ws.write_formula(row_idx, 8, f'=MAX(0, F{row_idx + 1}-G{row_idx + 1})')
                            ws.write_formula(row_idx, 9,
                                             f'=IF(G{row_idx + 1}=0, "AGOTADO", IF(G{row_idx + 1}<=E{row_idx + 1}, "URGENTE", "PEDIR"))')

                        rango_datos = f'A2:J{len(df) + 1}'

                        ws.conditional_format(rango_datos,
                                              {'type': 'formula', 'criteria': '=$G2=0', 'format': fmt_rojo})
                        ws.conditional_format(rango_datos,
                                              {'type': 'formula', 'criteria': '=$G2<$E2', 'format': fmt_naranja})
                        ws.conditional_format(rango_datos,
                                              {'type': 'formula', 'criteria': '=$G2=$E2', 'format': fmt_amarillo})

                        ws.set_column('A:J', 15)
                        ws.set_column('B:B', 30)

                        ws_chart = wb.add_worksheet('GRAFICA')
                        chart = wb.add_chart({'type': 'column'})

                        chart.add_series({
                            'name': 'Stock Actual',
                            'categories': ['PEDIDO', 1, 0, len(df), 0],
                            'values': ['PEDIDO', 1, 6, len(df), 6],
                            'fill': {'color': '#4CAF50'}
                        })

                        chart.add_series({
                            'name': 'Mínimo',
                            'values': ['PEDIDO', 1, 4, len(df), 4],
                            'fill': {'color': '#F44336'},
                            'overlap': -10
                        })

                        chart.set_title({'name': 'Análisis de Inventario Crítico'})
                        chart.set_x_axis({'name': 'Productos'})
                        chart.set_y_axis({'name': 'Cantidad'})
                        chart.set_size({'width': 1000, 'height': 500})

                        ws_chart.insert_chart('B2', chart)

                    messagebox.showinfo("OK", "Reporte Avanzado Generado con Éxito.")
                except Exception as e:
                    messagebox.showerror("Error", str(e))

    def ver_top_items_visual(self):
        win = tk.Toplevel(self.root)
        self.animar_ventana(win)
        win.title("Top Productos")
        tree = ttk.Treeview(win, columns=("i", "d", "v"), show="headings")
        tree.heading("i", text="Item");
        tree.heading("d", text="Desc");
        tree.heading("v", text="Vistas")
        tree.pack(fill=tk.BOTH, expand=True)
        con = self.conectar_bd()
        for r in con.execute(
                "SELECT item, descripcion, veces_buscado FROM inventario ORDER BY veces_buscado DESC LIMIT 20"):
            tree.insert("", "end", values=r)
        con.close()

    def generar_dashboard_salud(self):
        con = self.conectar_bd()
        df = pd.read_sql("SELECT * FROM inventario", con)
        con.close()
        if df.empty: return
        agotados = len(df[df['on_hand'] == 0])
        bajos = len(df[df['on_hand'] <= df['minimo']])
        ok = len(df) - bajos
        msg = f"Inventario Total: {len(df)}\n🔴 Agotados: {agotados}\n🟠 Bajos: {bajos}"
        if not messagebox.askyesno("KPI", f"{msg}\n\n¿Generar Dashboard Excel Completo?"): return
        f = filedialog.asksaveasfilename(defaultextension=".xlsx", initialfile="Dashboard_KPI.xlsx")
        if not f: return
        try:
            with pd.ExcelWriter(f, engine='xlsxwriter') as writer:
                wb = writer.book
                ws = wb.add_worksheet("Dashboard")

                # Datos para la grafica
                ws.write('A1', 'CATEGORIA')
                ws.write('B1', 'CANTIDAD')
                ws.write('A2', 'AGOTADOS')
                ws.write('B2', agotados)
                ws.write('A3', 'BAJO MINIMO')
                ws.write('B3', bajos - agotados)
                ws.write('A4', 'STOCK OK')
                ws.write('B4', ok)

                # Creacion de Grafica de Pastel Simple (mas compatible)
                chart = wb.add_chart({'type': 'pie'})
                chart.add_series({
                    'name': 'Salud del Inventario',
                    'categories': '=Dashboard!$A$2:$A$4',
                    'values': '=Dashboard!$B$2:$B$4',
                    'points': [
                        {'fill': {'color': '#FF0000'}},  # Rojo
                        {'fill': {'color': '#FF9900'}},  # Naranja
                        {'fill': {'color': '#008000'}}  # Verde
                    ],
                    # ETIQUETAS DE DATOS CON PORCENTAJE (SOLICITADO)
                    'data_labels': {'value': True, 'percentage': True, 'separator': '\n', 'position': 'best_fit',
                                    'font': {'bold': True}}
                })
                ws.insert_chart('D2', chart)

                df.to_excel(writer, sheet_name="Detalle", index=False)
            messagebox.showinfo("Éxito", "Dashboard generado correctamente.")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    # --- CRUD ---
    def popup_form(self, title, save_cmd):
        if self.rol_actual != 'admin': return  # PERMISO ESTRICTO
        top = tk.Toplevel(self.root)
        self.animar_ventana(top)
        top.geometry("300x520")
        tk.Label(top, text=title, font=("bold", 12)).pack(pady=10)

        entries = []
        labels = ["Cod", "Desc", "Cat", "Ubic", "Unidad", "Min", "Max", "Stock", "Precio"]
        vars_list = [self.var_item, self.var_desc, self.var_cat, self.var_loc, self.var_unidad, self.var_min,
                     self.var_max,
                     self.var_stock, self.var_precio]

        for l, v in zip(labels, vars_list):
            tk.Label(top, text=l).pack()
            e = tk.Entry(top, textvariable=v)
            e.pack()
            entries.append(e)

        btn_save = tk.Button(top, text="GUARDAR (Enter)", bg="green", fg="white",
                             command=lambda: [save_cmd(), top.destroy(), self.refrescar_todo()])

        for i in range(len(entries)):
            if i < len(entries) - 1:
                entries[i].bind("<Return>", lambda e, next_e=entries[i + 1]: next_e.focus())
            else:
                entries[i].bind("<Return>", lambda e: btn_save.invoke())

        btn_save.pack(pady=20)
        entries[0].focus()

    def abrir_ventana_nuevo(self):
        if self.rol_actual != 'admin': return
        for v in [self.var_item, self.var_desc, self.var_cat, self.var_loc]: v.set("")
        for v in [self.var_min, self.var_max, self.var_stock]: v.set(0)
        self.var_precio.set(0.0)
        self.var_unidad.set("PZA")

        def guardar():
            code = self.var_item.get().strip().upper()
            # CORRECCIÓN AQUÍ: 11 valores en total
            self.conectar_bd().execute("INSERT INTO inventario VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                       (code,
                                        self.var_desc.get(),
                                        self.var_cat.get(),
                                        self.var_loc.get(),
                                        self.var_min.get(),
                                        self.var_max.get(),
                                        self.var_stock.get(),
                                        0,
                                        self.var_precio.get(),
                                        self.var_unidad.get(),
                                        "")).connection.commit()

        self.popup_form("Nuevo Producto", guardar)

    def abrir_ventana_editar(self):
        if self.rol_actual != 'admin': return
        sel = self.tree.selection()
        if not sel: return
        iid = self.tree.item(sel[0])['values'][0]

        con = self.conectar_bd()
        r = con.execute("SELECT * FROM inventario WHERE item=?", (iid,)).fetchone()
        con.close()

        if r:
            self.var_item.set(r[0])
            self.var_desc.set(r[1])
            self.var_cat.set(r[2])
            self.var_loc.set(r[3])
            self.var_min.set(r[4])
            self.var_max.set(r[5])
            self.var_stock.set(r[6])
            # Manejo de la columna precio (si la tabla es vieja puede fallar el indice)
            try:
                self.var_precio.set(r[8])  # Indice 8
            except:
                self.var_precio.set(0.0)
            try:
                self.var_unidad.set(r[9])  # Indice 9 (unidad)
            except:
                self.var_unidad.set("PZA")

            def update():
                self.conectar_bd().execute(
                    "UPDATE inventario SET descripcion=?, categoria=?, localizacion=?, minimo=?, maximo=?, on_hand=?, precio=?, unidad=? WHERE item=?",
                    (self.var_desc.get(), self.var_cat.get(), self.var_loc.get(),
                     self.var_min.get(), self.var_max.get(), self.var_stock.get(), self.var_precio.get(),
                     self.var_unidad.get(),
                     self.var_item.get())).connection.commit()

            self.popup_form("Editar Producto", update)

    # --- BORRADO ---
    def eliminar_masivo(self):
        if self.rol_actual != 'admin': return
        seleccion = self.tree.selection()
        if not seleccion:
            messagebox.showwarning("Aviso", "Selecciona productos para borrar.")
            return

        if not messagebox.askyesno("Confirmar Borrado", f"¿Eliminar {len(seleccion)} productos?"):
            return

        con = self.conectar_bd()
        try:
            for sel_id in seleccion:
                item_code = self.tree.item(sel_id)['values'][0]
                con.execute("DELETE FROM inventario WHERE item=?", (item_code,))
            con.commit()
            messagebox.showinfo("Éxito", "Productos eliminados.")
        except Exception as e:
            messagebox.showerror("Error", str(e))
        finally:
            con.close()
            self.refrescar_todo()

    def eliminar_item(self):
        self.eliminar_masivo()

    # --- UTILIDADES ---
    def refrescar_todo(self, e=None):
        # 1. Limpiar campo de búsqueda
        self.entry_buscar.delete(0, tk.END)

        # 2. Resetear filtros de categoría
        for var in self.cat_vars.values():
            var.set(False)

        con = self.conectar_bd()
        # MODIFICADO: Solo admin ve todas por defecto, o basado en asignaciones
        if self.rol_actual != 'admin' and self.usuario_actual:
            mis_cats = [r[0] for r in
                        con.execute("SELECT categoria FROM asignaciones WHERE usuario=? ORDER BY categoria ASC",
                                    (self.usuario_actual,)).fetchall()]
            cats = mis_cats if mis_cats else [r[0] for r in con.execute(
                "SELECT DISTINCT categoria FROM inventario ORDER BY categoria ASC")]
        else:
            cats = [r[0] for r in con.execute("SELECT DISTINCT categoria FROM inventario ORDER BY categoria ASC")]

        con.close()

        self.combo_cat_conteo['values'] = cats

        # Guardar cache para el popup
        self.lista_categorias_cache = sorted(cats)

        self.buscar_producto()
        self.actualizar_fecha_datos_visual()

    def procesar_quick_scan_gestion(self, e):
        # Permitir conteo rapido a usuario? No, solo admin edita stock directo
        if self.rol_actual != 'admin': return
        if self.var_scan_gest_code.get():
            con = self.conectar_bd()
            con.execute("UPDATE inventario SET on_hand = on_hand + ? WHERE item = ?",
                        (self.var_scan_gest_qty.get(), self.var_scan_gest_code.get()))
            con.commit()
            con.close()
            self.mostrar_detalle(None)
            self.refrescar_todo()

    def cerrar_sesion(self):
        self.usuario_actual = ""
        self.rol_actual = ""
        self.permisos_actuales = []
        self.lbl_usuario.config(text="SIN SESIÓN", fg="#ef5350")
        self.sistema_bloqueado = False
        self.bloquear_controles()
        self.mostrar_login()

    def bloquear_controles(self):
        # Botones bloqueados al cerrar sesión
        # Nota: Los botones que ahora están en el menú se controlan dentro de 'mostrar_menu_general'
        # Aquí solo desactivamos los que quedaron visibles
        for b in [self.btn_galeria, self.btn_menu_general]:
            try:
                b.config(state="disabled")
            except:
                pass
        # Limpiar arbol
        for i in self.tree.get_children():
            self.tree.delete(i)

    def abrir_gestion_usuarios(self):
        if self.rol_actual != "admin": messagebox.showwarning("Acceso", "Solo admin."); return
        win = tk.Toplevel(self.root)
        self.animar_ventana(win)
        win.title("Gestión Usuarios")
        win.geometry("650x500")

        fr_add = tk.LabelFrame(win, text="Crear/Modificar", padx=5, pady=5)
        fr_add.pack(fill=tk.X)
        v_u, v_p = tk.StringVar(), tk.StringVar()
        v_r = ttk.Combobox(fr_add, values=["user", "admin"], width=5)
        v_r.set("user")

        tk.Label(fr_add, text="User:").pack(side=tk.LEFT)
        tk.Entry(fr_add, textvariable=v_u, width=12).pack(side=tk.LEFT, padx=2)
        tk.Label(fr_add, text="Pass:").pack(side=tk.LEFT)
        tk.Entry(fr_add, textvariable=v_p, width=12).pack(side=tk.LEFT, padx=2)
        v_r.pack(side=tk.LEFT, padx=2)

        # Checkbox permisos
        v_perm_stock = tk.BooleanVar()
        tk.Checkbutton(fr_add, text="Ver Stock (On Hand)", variable=v_perm_stock).pack(side=tk.LEFT, padx=5)

        def refresh_users():
            for i in t.get_children(): t.delete(i)
            con = self.conectar_bd()
            try:
                rows = con.execute("SELECT usuario, password, rol, estado, permisos FROM usuarios").fetchall()
            except:
                rows = con.execute("SELECT usuario, password, rol, estado, '' FROM usuarios").fetchall()
            for r in rows: t.insert("", "end", values=r)
            con.close()

        def add_update_user():
            permisos = []
            if v_perm_stock.get(): permisos.append("VER_STOCK")
            perm_str = ",".join(permisos)

            try:
                con = self.conectar_bd()
                con.execute(
                    "INSERT OR REPLACE INTO usuarios (usuario, password, rol, estado, permisos) VALUES (?, ?, ?, 'ACTIVO', ?)",
                    (v_u.get(), v_p.get(), v_r.get(), perm_str))
                con.commit()
                con.close()
                refresh_users()
                messagebox.showinfo("OK", "Usuario guardado/actualizado")
            except Exception as e:
                messagebox.showerror("Error", str(e))

        def mod_pass():
            sel = t.selection()
            if not sel: return
            u = t.item(sel[0])['values'][0]
            new = simpledialog.askstring("Pass", f"Nueva contraseña para {u}:")
            if new:
                con = self.conectar_bd()
                con.execute("UPDATE usuarios SET password=? WHERE usuario=?", (new, u))
                con.commit()
                con.close()
                refresh_users()
                messagebox.showinfo("Hecho", "Contraseña cambiada")

        def block_user():
            sel = t.selection()
            if not sel: return
            u = t.item(sel[0])['values'][0]
            if u == "admin": return
            con = self.conectar_bd()
            st = con.execute("SELECT estado FROM usuarios WHERE usuario=?", (u,)).fetchone()[0]
            new = "BLOQUEADO" if st == "ACTIVO" else "ACTIVO"
            con.execute("UPDATE usuarios SET estado=? WHERE usuario=?", (new, u))
            con.commit()
            con.close()
            refresh_users()

        # --- FUNCION ELIMINAR USUARIO NUEVA ---
        def delete_user():
            sel = t.selection()
            if not sel: return
            u = t.item(sel[0])['values'][0]
            if u == "admin":
                messagebox.showerror("Error", "No se puede eliminar al admin principal")
                return
            if messagebox.askyesno("Confirmar", f"¿Eliminar usuario {u}?"):
                con = self.conectar_bd()
                con.execute("DELETE FROM usuarios WHERE usuario=?", (u,))
                con.commit()
                con.close()
                refresh_users()

        fr_btns = tk.Frame(fr_add)
        fr_btns.pack(side=tk.BOTTOM, pady=5, fill=tk.X)

        tk.Button(fr_btns, text="GUARDAR / ACTUALIZAR", bg="green", fg="white", command=add_update_user).pack(
            side=tk.LEFT, padx=5)
        tk.Button(fr_btns, text="BLOQUEAR/DESBLOQ", bg="orange", fg="white", command=block_user).pack(side=tk.LEFT,
                                                                                                      padx=5)
        tk.Button(fr_btns, text="🔑 CAMBIAR PASS", bg="#1976d2", fg="white", command=mod_pass).pack(side=tk.LEFT, padx=5)
        tk.Button(fr_btns, text="🗑 ELIMINAR", bg="#b71c1c", fg="white", command=delete_user).pack(side=tk.LEFT, padx=5)

        t = ttk.Treeview(win, columns=("u", "p", "r", "s", "perm"), show="headings")
        t.heading("u", text="User");
        t.column("u", width=100)
        t.heading("p", text="Pass");
        t.column("p", width=100)
        t.heading("r", text="Rol");
        t.column("r", width=80)
        t.heading("s", text="Estado");
        t.column("s", width=80)
        t.heading("perm", text="Permisos");
        t.column("perm", width=150)
        t.pack(fill=tk.BOTH, expand=True)

        def on_select(e):
            sel = t.selection()
            if not sel: return
            val = t.item(sel[0])['values']
            v_u.set(val[0])
            v_p.set(val[1])
            v_r.set(val[2])
            # Checkbox logic
            perms = str(val[4])
            v_perm_stock.set("VER_STOCK" in perms)

        t.bind("<<TreeviewSelect>>", on_select)
        refresh_users()

    def mostrar_login(self):
        # Evitar múltiples ventanas
        if hasattr(self, 'login_win') and self.login_win.winfo_exists():
            self.login_win.lift()
            return

        self.login_win = tk.Toplevel(self.root)
        self.animar_ventana(self.login_win)
        self.login_win.geometry("300x220")
        # Si cierran login, cierran app (opcional, aqui solo cierra ventana)
        self.login_win.protocol("WM_DELETE_WINDOW", lambda: sys.exit(0))

        tk.Label(self.login_win, text="ACCESO", font=("bold", 12)).pack(pady=10)
        u = tk.Entry(self.login_win);
        u.pack(pady=5)
        p = tk.Entry(self.login_win, show="*");
        p.pack(pady=5)
        u.focus()

        def login(e=None):
            try:
                r = self.conectar_bd().execute(
                    "SELECT usuario, password, rol, estado, permisos FROM usuarios WHERE usuario=? AND password=?",
                    (u.get(), p.get())).fetchone()
            except:
                # Compatibilidad si no existe col permisos aun
                r = self.conectar_bd().execute(
                    "SELECT usuario, password, rol, estado FROM usuarios WHERE usuario=? AND password=?",
                    (u.get(), p.get())).fetchone()
                if r: r = r + ("",)  # Agregar permiso vacio

            if r:
                if r[3] == "BLOQUEADO": messagebox.showerror("Stop", "Usuario Bloqueado"); return
                self.rol_actual = r[2]
                self.usuario_actual = r[0]

                # Cargar permisos
                raw_perms = r[4] if r[4] else ""
                self.permisos_actuales = raw_perms.split(",")

                self.lbl_usuario.config(text=f"Usuario: {r[0]} ({r[2]})", fg="#80cbc4")
                self.var_auditor_name.set(r[0])

                state = "normal" if r[2] == "admin" else "disabled"

                # Habilitar el botón de menú general y otros accesos
                self.btn_menu_general.config(state="normal")
                self.btn_galeria.config(state="normal")
                self.btn_ext_data.config(state="normal")

                # --- NUEVO: PERMISOS EN EL MENÚ ---
                # Como los botones ya no están visibles, la lógica se mueve a 'mostrar_menu_general'
                # que chequea self.rol_actual cuando se hace click.

                # Botones que siguen visibles en otras pestañas
                if r[2] != "admin":
                    self.btn_imp_data.config(state="disabled")
                else:
                    self.btn_imp_data.config(state="normal")

                self.login_win.destroy()
                self.refrescar_todo()
            else:
                messagebox.showerror("Error", "Datos incorrectos")

        u.bind("<Return>", lambda e: p.focus())
        p.bind("<Return>", login)
        tk.Button(self.login_win, text="ENTRAR", command=login, bg="#0277bd", fg="white").pack(pady=10)

    def configurar_atajos(self):
        self.root.bind('<F5>', lambda e: self.refrescar_todo())

    # --- ATAJOS Y MENU CONTEXTUAL ---
    def habilitar_edicion_universal(self):
        def select_all(event):
            try:
                event.widget.select_range(0, 'end')
                event.widget.icursor('end')
                return 'break'
            except:
                pass

        self.root.bind_class("Entry", "<Control-a>", select_all)
        self.root.bind_class("Entry", "<Control-A>", select_all)
        self.menu_contextual = tk.Menu(self.root, tearoff=0)
        self.menu_contextual.add_command(label="Cortar",
                                         command=lambda: self.root.focus_get().event_generate('<<Cut>>'))
        self.menu_contextual.add_command(label="Copiar",
                                         command=lambda: self.root.focus_get().event_generate('<<Copy>>'))
        self.menu_contextual.add_command(label="Pegar",
                                         command=lambda: self.root.focus_get().event_generate('<<Paste>>'))

        def mostrar_menu(event):
            try:
                if isinstance(event.widget, (tk.Entry, ttk.Entry, tk.Text, ttk.Combobox)):
                    self.menu_contextual.tk_popup(event.x_root, event.y_root)
            except:
                pass

        self.root.bind_all("<Button-3>", mostrar_menu)

    def menu_tabla(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid: return
        self.tree.selection_set(iid)
        vals = self.tree.item(iid)['values']
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label=f"📄 Copiar CÓDIGO: {vals[0]}", command=lambda: self.copy_clip(vals[0]))
        m.add_command(label=f"📝 Copiar DESCRIPCIÓN", command=lambda: self.copy_clip(vals[1]))
        m.add_separator()
        m.add_command(label="🔍 Ver Foto con Zoom", command=lambda: self.abrir_visor_zoom(vals[0]))
        m.tk_popup(event.x_root, event.y_root)

    def copy_clip(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(str(text))

    # --- FOTOS Y ZOOM ---
    def al_mover_mouse_tabla(self, event):
        item = self.tree.identify_row(event.y)
        for i in self.tree.get_children():
            tags = list(self.tree.item(i, "tags"))
            if "HOVER" in tags:
                tags.remove("HOVER")
                self.tree.item(i, tags=tags)
        if item:
            tags = list(self.tree.item(item, "tags"))
            if "HOVER" not in tags:
                tags.append("HOVER")
                self.tree.item(item, tags=tags)
            if item != self.ultimo_item_hover:
                self.ultimo_item_hover = item
                self.mostrar_popup_foto(item, event.x_root, event.y_root)

    def al_salir_mouse_tabla(self, event):
        self.destruir_popup()

    def destruir_popup(self):
        if self.ventana_flotante:
            self.ventana_flotante.destroy()
            self.ventana_flotante = None
            self.ultimo_item_hover = None

    def mostrar_popup_foto(self, item_id, x, y):
        self.destruir_popup()
        vals = self.tree.item(item_id)['values']
        cod = vals[0]
        p = os.path.join(CARPETA_FOTOS, f"{cod}.jpg")
        if not os.path.exists(p): return
        try:
            self.ventana_flotante = tk.Toplevel(self.root)
            self.ventana_flotante.wm_overrideredirect(True)
            self.ventana_flotante.attributes('-topmost', True)
            fr = tk.Frame(self.ventana_flotante, bg="white", bd=2, relief="solid")
            fr.pack()
            im = Image.open(p)
            im.thumbnail((200, 200))
            # --- CORRECCIÓN CLAVE: ASIGNAR A VARIABLE Y GUARDAR REFERENCIA ---
            photo = ImageTk.PhotoImage(im)
            l = tk.Label(fr, image=photo, bg="white", text="Clic para Zoom", compound="bottom", font=("Arial", 8))
            l.image = photo  # Referencia crítica
            l.pack()
            l.bind("<Button-1>", lambda e: self.abrir_visor_zoom(cod))
            l.bind("<Enter>", lambda e: l.config(cursor="hand2"))
            self.ventana_flotante.geometry(f"+{x + 25}+{y + 25}")
            self.animar_ventana(self.ventana_flotante)
        except:
            pass

    def abrir_visor_zoom(self, cod):
        p = os.path.join(CARPETA_FOTOS, f"{cod}.jpg")
        if not os.path.exists(p):
            messagebox.showinfo("Info", "Este producto no tiene foto.")
            return
        top = tk.Toplevel(self.root)
        top.title(f"Visor: {cod}")
        top.geometry("800x600")
        self.zoom_scale = 1.0
        self.orig_img = Image.open(p)
        fr_ctrl = tk.Frame(top, bg="#263238", pady=5)
        fr_ctrl.pack(fill=tk.X)
        tk.Button(fr_ctrl, text="➕ Zoom In", command=lambda: change_zoom(0.1)).pack(side=tk.LEFT, padx=10)
        tk.Button(fr_ctrl, text="➖ Zoom Out", command=lambda: change_zoom(-0.1)).pack(side=tk.LEFT, padx=10)
        tk.Label(fr_ctrl, text="Usa la Rueda del Mouse", fg="white", bg="#263238").pack(side=tk.RIGHT, padx=10)
        fr_canv = tk.Frame(top)
        fr_canv.pack(fill=tk.BOTH, expand=True)
        vbar = tk.Scrollbar(fr_canv, orient=tk.VERTICAL)
        hbar = tk.Scrollbar(fr_canv, orient=tk.HORIZONTAL)
        vbar.pack(side=tk.RIGHT, fill=tk.Y)
        hbar.pack(side=tk.BOTTOM, fill=tk.X)
        canvas = tk.Canvas(fr_canv, bg="#333", xscrollcommand=hbar.set, yscrollcommand=vbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vbar.config(command=canvas.yview)
        hbar.config(command=canvas.xview)

        def show_image():
            w, h = self.orig_img.size
            new_w = int(w * self.zoom_scale)
            new_h = int(h * self.zoom_scale)
            if new_w <= 0 or new_h <= 0: return
            im_resized = self.orig_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(im_resized)
            canvas.delete("all")
            canvas.create_image(new_w // 2, new_h // 2, image=photo, anchor="center")
            canvas.image = photo
            canvas.config(scrollregion=(0, 0, new_w, new_h))

        def change_zoom(delta):
            self.zoom_scale += delta
            if self.zoom_scale < 0.1: self.zoom_scale = 0.1
            show_image()

        def wheel(event):
            if event.delta > 0:
                change_zoom(0.1)
            else:
                change_zoom(-0.1)

        canvas.bind("<MouseWheel>", wheel)
        canvas.bind("<Button-4>", lambda e: change_zoom(0.1))
        canvas.bind("<Button-5>", lambda e: change_zoom(-0.1))
        show_image()


if __name__ == "__main__":
    root = tk.Tk()
    app = InventarioApp(root)
    root.mainloop()
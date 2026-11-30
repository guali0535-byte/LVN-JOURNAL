# -*- coding: utf-8 -*-
"""Widget de escritorio Premarket (pywebview).

Ventana SIEMPRE ENCIMA (on_top) que flota sobre cualquier app: ATAS, X,
Discord... sin marco, arrastrable desde su cabecera, con esquinas
arrastrables para agrandar/achicar, botones A-/A+, minimizar y cerrar.

Se abre desde GexJournal: POST /api/widget/open  (o manualmente:
pythonw desktop_widget.py)
"""
import webview

URL = 'http://127.0.0.1:5000/widget'

# tamanos S / M / L (ancho, alto) para los botones A-/A+
SIZES = [(330, 560), (380, 660), (450, 790)]
MIN_W, MIN_H = 300, 140
MAX_W, MAX_H = 900, 1200


class Api:
    """Metodos que el JS de la pagina llama con pywebview.api.xxx().

    IMPORTANTE: se pasa una INSTANCIA (js_api=Api()), no la clase.
    pywebview no instancia clases; con la clase los metodos llegan
    'unbound' y toda llamada falla en silencio.
    La ventana es la unica de la app -> webview.windows[0].
    Los tamanos/posiciones van en pixeles LOGICOS (pywebview aplica DPI).
    """

    def __init__(self):
        self.idx = 1          # tamano actual (M)
        self.minimized = False

    @property
    def win(self):
        return webview.windows[0] if webview.windows else None

    # ---- tamano por botones ----
    def _apply(self):
        w, h = SIZES[self.idx]
        if self.minimized:
            h = 60
        if self.win:
            self.win.resize(w, h)
        return {'idx': self.idx, 'minimized': self.minimized}

    def shrink(self):
        if self.idx > 0:
            self.idx -= 1
        return self._apply()

    def grow(self):
        if self.idx < len(SIZES) - 1:
            self.idx += 1
        return self._apply()

    def set_size(self, i):
        self.idx = max(0, min(len(SIZES) - 1, int(i)))
        return self._apply()

    # ---- redimension por esquinas (arrastrar) ----
    def resize_to(self, w, h, x=None, y=None):
        """Tamano libre desde las esquinas. w/h logicos; x/y opcionales para
        mover (esquinas superiores/izquierda)."""
        try:
            w = max(MIN_W, min(MAX_W, int(w)))
            h = max(MIN_H, min(MAX_H, int(h)))
        except (TypeError, ValueError):
            return {'ok': False}
        if not self.win or self.minimized:
            return {'ok': False}
        self.win.resize(w, h)
        if x is not None and y is not None:
            try:
                self.win.move(int(x), int(y))
            except Exception:
                pass
        return {'ok': True, 'w': w, 'h': h}

    # ---- minimizar / restaurar (queda solo la barra de titulo) ----
    def minimize(self):
        self.minimized = True
        return self._apply()

    def restore(self):
        self.minimized = False
        return self._apply()

    # ---- cerrar ----
    def close(self):
        if self.win:
            self.win.destroy()


def main():
    webview.create_window(
        'GexJournal · Premarket',
        URL,
        js_api=Api(),             # instancia, no clase
        width=SIZES[1][0], height=SIZES[1][1],
        frameless=True,           # sin barra de titulo de Windows
        easy_drag=False,          # el drag lo maneja la clase pywebview-drag-region
        on_top=True,              # SIEMPRE ENCIMA de cualquier app
        # NOTA: transparent=True provoca repintados congelados (ventana
        # layered) en WebView2/Windows -> fondo solido
        background_color='#0d1420',
        min_size=(MIN_W, MIN_H),
    )
    webview.start(debug=False)


if __name__ == '__main__':
    main()

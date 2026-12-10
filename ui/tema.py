"""Identidad visual de Repon: colores, tipografía, CSS y estilo común de gráficas.

Paleta de series validada para daltonismo (verde, azul, naranja, violeta, mostaza) con el
validador de la guía de visualización. Los colores de estado (bien / atención / crítico) se
reservan para estados y siempre van acompañados de texto.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# Marca y superficies
MARCA = "#146C43"
MARCA_SUAVE = "#E7F2EC"
ORO = "#B8862B"
FONDO = "#F5F6F3"
TARJETA = "#FFFFFF"
BORDE = "#E2E6E0"
TEXTO = "#1C2320"
TEXTO_2 = "#5F6B64"
GRILLA = "#EEF1EC"

# Series (orden fijo, nunca se reciclan)
SERIES = ["#178A55", "#2F7ED8", "#E8833A", "#7A5BD6", "#D9A400"]
VERDE, AZUL, NARANJA, VIOLETA, MOSTAZA = SERIES
GRIS = "#A3ACA6"

# Estados
BIEN = "#178A55"
ATENCION = "#C98A00"
CRITICO = "#C8423A"

SEG_COLOR = {"Paga bien": BIEN, "Paga con retraso": ATENCION, "Requiere seguimiento": CRITICO, "Sin datos suficientes": GRIS}
MODELO_COLOR = {"Promedio 7 días": NARANJA, "Promedio por día de semana": AZUL, "Gradient Boosting": VERDE}

ETIQUETA_AREA = {
    "Cocina": "Cocina", "Condimentos": "Condimentos", "Bebidas": "Bebidas", "Chucheria": "Chuchería",
    "Aseo": "Aseo", "Lacteos": "Lácteos", "Panaderia": "Panadería", "Otros": "Otros",
}
DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
PLOTLY_CFG = {"displayModeBar": False, "responsive": True}

px.defaults.template = "plotly_white"
px.defaults.color_discrete_sequence = SERIES


# ------------------------------------------------------------------ formato


def lps(valor, decimales: int = 0) -> str:
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return "L. —"
    return f"L. {float(valor):,.{decimales}f}"


def pct(valor) -> str:
    return "—" if valor is None or pd.isna(valor) else f"{100 * float(valor):.0f}%"


def area(nombre: str) -> str:
    return ETIQUETA_AREA.get(nombre, nombre)


def fecha_larga(f) -> str:
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    dias = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
    f = pd.Timestamp(f)
    return f"{dias[f.day_of_week]} {f.day} de {meses[f.month - 1]} de {f.year}"


# ------------------------------------------------------------------ CSS


def css() -> None:
    """Estilos SOLO de los componentes propios de Repon (clases .aviso, .seccion, .vacio, …).

    Tipografía, colores, radios, tarjetas, tablas y barra lateral se configuran en
    .streamlit/config.toml. No se tocan clases internas de Streamlit: forzar una fuente sobre
    ellas reemplaza la fuente de los iconos (Material Symbols) y los muestra como texto encimado.
    """
    st.html(
        f"""
        <style>
          .aviso {{display: flex; gap: .85rem; align-items: flex-start; background: {TARJETA}; border: 1px solid {BORDE};
                   border-left: 4px solid var(--c); border-radius: 10px; padding: .75rem .95rem; margin-bottom: .55rem;}}
          .aviso .tag {{flex: 0 0 auto; min-width: 5.6rem; text-align: center; font-size: .7rem; font-weight: 700;
                        text-transform: uppercase; letter-spacing: .05em; line-height: 1.5;
                        color: var(--c); background: var(--f); border-radius: 6px; padding: .12rem .5rem; margin-top: .12rem;}}
          .aviso .cuerpo {{min-width: 0; overflow-wrap: anywhere;}}
          .aviso .t {{font-weight: 600; color: {TEXTO}; font-size: .95rem; line-height: 1.4;}}
          .aviso .d {{color: {TEXTO_2}; font-size: .87rem; line-height: 1.45; margin-top: .15rem;}}
          .aviso.critico {{--c: {CRITICO}; --f: #FBEDEB;}}
          .aviso.atencion {{--c: #9A6A00; --f: #FBF3E1;}}
          .aviso.bien {{--c: {BIEN}; --f: #E6F4EC;}}
          .aviso.info {{--c: #2366B3; --f: #E9F1FC;}}
          .seccion {{margin: .4rem 0 .35rem 0;}}
          .seccion .t {{font-size: 1.08rem; font-weight: 650; color: {TEXTO}; line-height: 1.3;}}
          .seccion .d {{color: {TEXTO_2}; font-size: .88rem; margin-top: .1rem;}}
          .nota {{color: {TEXTO_2}; font-size: .86rem;}}
          .total-grande {{font-size: 2rem; font-weight: 750; color: {TEXTO}; letter-spacing: -.02em; line-height: 1.15;}}
          .rotulo {{color: {TEXTO_2}; font-size: .8rem; font-weight: 600; text-transform: uppercase; letter-spacing: .05em;}}
          .vacio {{text-align: center; padding: 2.2rem 1rem; border: 1px dashed {BORDE}; border-radius: 12px; background: {TARJETA};}}
          .vacio .t {{font-weight: 650; font-size: 1.05rem; color: {TEXTO};}}
          .vacio .d {{color: {TEXTO_2}; font-size: .9rem; margin-top: .25rem;}}
          .barra-progreso {{height: 8px; background: {GRILLA}; border-radius: 99px; overflow: hidden; margin-top: .6rem;}}
          .barra-progreso div {{height: 100%; background: {MARCA};}}
          @media (max-width: 640px) {{
            .aviso {{flex-direction: column; gap: .4rem;}}
          }}
        </style>
        """
    )


# ------------------------------------------------------------------ gráficas


def layout(fig: go.Figure, titulo: str = "", height: int = 320, leyenda: bool = False, cartesiano: bool = True) -> go.Figure:
    fig.update_layout(
        title=dict(text=titulo, font=dict(size=15, color=TEXTO), x=0, xanchor="left", y=0.97) if titulo else None,
        margin=dict(l=8, r=16, t=48 if titulo else 12, b=8),
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=TEXTO, size=12.5, family="Inter, Segoe UI, system-ui, sans-serif"),
        showlegend=leyenda,
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, xanchor="left", title_text="", font=dict(color=TEXTO_2)),
        hoverlabel=dict(bgcolor=TARJETA, font_size=12.5, font_color=TEXTO, bordercolor=BORDE),
        bargap=0.35,
    )
    if leyenda and titulo:
        fig.update_layout(margin=dict(l=8, r=16, t=72, b=8), legend=dict(y=1.02))
    if cartesiano:
        fig.update_xaxes(showgrid=False, zeroline=False, linecolor=BORDE, tickfont=dict(color=TEXTO_2), title=None)
        fig.update_yaxes(showgrid=True, gridcolor=GRILLA, zeroline=False, tickfont=dict(color=TEXTO_2), title=None)
    return fig


def mostrar(fig: go.Figure) -> None:
    st.plotly_chart(fig, width="stretch", config=PLOTLY_CFG)


def dinero_y(fig: go.Figure) -> go.Figure:
    fig.update_yaxes(tickprefix="L. ", tickformat=",.0f", rangemode="tozero")
    return fig


def dinero_x(fig: go.Figure) -> go.Figure:
    fig.update_xaxes(tickprefix="L. ", tickformat=",.0f", rangemode="tozero")
    return fig


def barras_h(df, cat, valor, titulo="", color=VERDE, formato="lps", height=320, etiquetas=True) -> go.Figure:
    """Barras horizontales ordenadas, con valor escrito al final de cada barra."""
    texto = {"lps": df[valor].map(lambda v: f"L. {v:,.0f}"), "pct": df[valor].map(lambda v: f"{100 * v:.0f}%"),
             "num": df[valor].map(lambda v: f"{v:,.1f}")}[formato]
    hover = {"lps": "%{y}<br>L. %{x:,.0f}<extra></extra>", "pct": "%{y}<br>%{x:.1%}<extra></extra>",
             "num": "%{y}<br>%{x:,.2f}<extra></extra>"}[formato]
    fig = go.Figure(go.Bar(x=df[valor], y=df[cat], orientation="h", marker=dict(color=color, cornerradius=4),
                           text=texto if etiquetas else None, textposition="outside", cliponaxis=False,
                           textfont=dict(color=TEXTO_2, size=11.5), hovertemplate=hover))
    fig = layout(fig, titulo, height=height)
    fig.update_layout(margin=dict(l=8, r=56, t=48 if titulo else 12, b=8), bargap=0.4)
    fig.update_xaxes(showgrid=False, showticklabels=False)
    fig.update_yaxes(showgrid=False)
    return fig


def linea_ventas(diario: pd.DataFrame, titulo="", dias: int = 90, height: int = 340) -> go.Figure:
    d = diario.copy().sort_values("fecha")
    d["fecha"] = pd.to_datetime(d["fecha"])
    d["media7"] = d["ingreso"].rolling(7, min_periods=1).mean()
    d = d.loc[d["fecha"] > d["fecha"].max() - pd.Timedelta(days=dias)]
    finde = d["fecha"].dt.day_of_week >= 5
    hov = "%{x|%d/%m/%Y}<br>L. %{y:,.0f}<extra></extra>"
    fig = go.Figure()
    fig.add_scatter(x=d.loc[~finde, "fecha"], y=d.loc[~finde, "ingreso"], mode="markers", name="Entre semana",
                    marker=dict(size=8, color=VERDE, opacity=0.3, line=dict(color=TARJETA, width=1)), hovertemplate=hov)
    fig.add_scatter(x=d.loc[finde, "fecha"], y=d.loc[finde, "ingreso"], mode="markers", name="Fin de semana",
                    marker=dict(size=8, color=NARANJA, opacity=0.75, line=dict(color=TARJETA, width=1)), hovertemplate=hov)
    fig.add_scatter(x=d["fecha"], y=d["media7"], mode="lines", name="Promedio de 7 días",
                    line=dict(color=VERDE, width=2.5), hovertemplate="Promedio 7 días<br>L. %{y:,.0f}<extra></extra>")
    fig = layout(fig, titulo, height=height, leyenda=True)
    fig.update_xaxes(tickformat="%d %b")
    fig.update_layout(hovermode="closest")
    return dinero_y(fig)

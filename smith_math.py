"""Motor matematico da Carta de Smith, baseado em scikit-rf.

Este modulo concentra toda a matematica de RF usada pelo app (conversoes
Gamma<->z<->y, SWR, escalas em dB, linha com perdas e a geometria auxiliar de
casamento por toco). Nao depende de PySide6/PyQtGraph/matplotlib.
"""

import numpy as np
import skrf.tlineFunctions as _tf
import skrf.mathFunctions as _mf


# ---------------------------------------------------------------------------
# Conversoes basicas Gamma <-> z (impedancia normalizada) <-> y (admitancia)
# ---------------------------------------------------------------------------

def _match_shape(result, reference):
    """skrf sempre retorna ndarray; se a entrada era escalar, devolve escalar."""
    if np.isscalar(reference) or (isinstance(reference, complex)):
        return complex(np.asarray(result).reshape(-1)[0])
    arr = np.asarray(reference)
    if arr.ndim == 0:
        return complex(np.asarray(result).reshape(-1)[0])
    return result


def gamma_from_z(z, z0=1.0):
    """Coeficiente de reflexao Gamma a partir da impedancia (normalizada se z0=1)."""
    return _match_shape(_tf.zl_2_Gamma0(z0, z), z)


def z_from_gamma(gamma, z0=1.0):
    """Impedancia a partir do coeficiente de reflexao Gamma."""
    return _match_shape(_tf.Gamma0_2_zl(z0, gamma), gamma)


def y_from_z(z):
    """Admitancia normalizada a partir da impedancia normalizada."""
    return 1.0 / z


def gamma_admittance_point(gamma):
    """Ponto de admitancia correspondente (diametralmente oposto na carta)."""
    return -gamma


# ---------------------------------------------------------------------------
# SWR / dB / coeficientes derivados de |Gamma|
# ---------------------------------------------------------------------------

def swr_from_gamma(gamma):
    """SWR = (1+|Gamma|) / (1-|Gamma|)."""
    return np.real(_tf.Gamma0_2_swr(gamma))


def gamma_mag_from_swr(swr):
    """|Gamma| a partir do SWR."""
    swr = np.asarray(swr, dtype=float)
    return (swr - 1.0) / (swr + 1.0)


def db_from_magnitude(mag):
    """Conversao magnitude -> dB (20*log10)."""
    return _mf.magnitude_2_db(mag)


def magnitude_from_db(db):
    """Conversao dB -> magnitude (20*log10 inverso)."""
    return _mf.db_2_magnitude(db)


def complex_magnitude(z):
    return _mf.complex_2_magnitude(z)


def return_loss_db(gamma):
    """Return Loss [dB] = -20*log10(|Gamma|)."""
    return -db_from_magnitude(complex_magnitude(gamma))


def gamma_mag_from_return_loss_db(rl_db):
    return magnitude_from_db(-np.asarray(rl_db, dtype=float))


def attenuation_db(gamma):
    """ATTEN. (dB) = -10*log10(|Gamma|)."""
    return -10.0 * np.log10(complex_magnitude(gamma))


def gamma_mag_from_attenuation_db(att_db):
    return 10.0 ** (-np.asarray(att_db, dtype=float) / 10.0)


def dbs_from_swr(swr):
    """dBS = 20*log10(SWR)."""
    return db_from_magnitude(swr)


def swr_from_dbs(dbs):
    return magnitude_from_db(np.asarray(dbs, dtype=float))


def swr_loss_coefficient(gamma):
    """S.W.R. LOSS COEFF. = (1+|Gamma|^2) / (1-|Gamma|^2)."""
    p = complex_magnitude(gamma) ** 2
    return (1.0 + p) / (1.0 - p)


def gamma_mag_from_swr_loss_coefficient(loss):
    loss = np.asarray(loss, dtype=float)
    return np.sqrt(np.clip((loss - 1.0) / (loss + 1.0), 0.0, None))


def reflection_coefficient_power(gamma):
    """REFLECTION COEFFICIENT, P = |Gamma|^2."""
    return complex_magnitude(gamma) ** 2


def gamma_mag_from_reflection_coefficient_power(p):
    return np.sqrt(np.clip(np.asarray(p, dtype=float), 0.0, None))


def transmission_coefficient_power(gamma):
    """TRANSM. COEFF. P = 1 - |Gamma|^2."""
    return 1.0 - complex_magnitude(gamma) ** 2


def rfl_loss_db(gamma):
    """RFL. LOSS [dB] = -10*log10(1-|Gamma|^2)."""
    return -10.0 * np.log10(transmission_coefficient_power(gamma))


def sw_peak_constant_p(gamma):
    """S.W. PEAK (CONST. P) = sqrt(SWR)."""
    return np.sqrt(swr_from_gamma(gamma))


def transmission_coefficient_ei(gamma):
    """TRANSM. COEFF, E ou I = |1+Gamma|."""
    return complex_magnitude(1.0 + gamma)


# ---------------------------------------------------------------------------
# Rotacao ao longo da linha de transmissao (sem perdas)
# ---------------------------------------------------------------------------

def rotate_gamma_towards_generator(gamma, length_over_lambda):
    """Gira Gamma no sentido horario (rumo ao gerador) por length_over_lambda*lambda."""
    theta = length_over_lambda * 4.0 * np.pi
    return gamma * np.exp(-1j * theta)


def rotate_gamma_towards_load(gamma, length_over_lambda):
    """Gira Gamma no sentido anti-horario (rumo a carga) por length_over_lambda*lambda."""
    theta = length_over_lambda * 4.0 * np.pi
    return gamma * np.exp(1j * theta)


# ---------------------------------------------------------------------------
# Linha de transmissao com perdas: Gamma(z) = Gamma_L * exp(-2*(alpha+j*beta)*z)
#
# Nota: mantido como formula fechada em numpy (nao via skrf.media.Media),
# pois os objetos Media/DefinedGammaZ0 do scikit-rf sao pensados para cadeias
# S-parameter multiporta; aqui precisamos de uma varredura parametrica simples
# de Gamma(z) para uma unica linha, o que a forma fechada resolve com menos
# overhead e mesma precisao.
# ---------------------------------------------------------------------------

def lossy_line_gamma(gamma_l, alpha_np_m, beta_rad_m, z_m):
    """Retorna o array de Gamma(z) para z_m (array) ao longo da linha com perdas."""
    z_m = np.asarray(z_m, dtype=float)
    return gamma_l * np.exp(-2.0 * (alpha_np_m + 1j * beta_rad_m) * z_m)


# ---------------------------------------------------------------------------
# Geometria: interseccao de dois circulos (usada no toco simples e duplo)
# ---------------------------------------------------------------------------

def circle_intersections(c1, r1, c2, r2):
    """Pontos de interseccao entre dois circulos no plano complexo.

    c1, c2: centros (complex). r1, r2: raios (float).
    Retorna uma lista com 0, 1 ou 2 pontos complexos.
    """
    d = abs(c2 - c1)
    if d > r1 + r2 or d < abs(r1 - r2) or d == 0:
        return []

    a = (r1 ** 2 - r2 ** 2 + d ** 2) / (2 * d)
    h_sq = r1 ** 2 - a ** 2
    h = np.sqrt(max(h_sq, 0.0))

    dir_vec = (c2 - c1) / d
    mid = c1 + a * dir_vec
    perp = 1j * dir_vec

    if h == 0:
        return [mid]
    return [mid + h * perp, mid - h * perp]


# ---------------------------------------------------------------------------
# Casamento por toco simples (curto-circuito / circuito aberto,
# serie / paralelo): utilitarios de susceptancia/reatancia <-> comprimento
# ---------------------------------------------------------------------------

def gamma_of_susceptance(b_stub):
    """Gamma correspondente a uma admitancia puramente imaginaria y = j*b_stub
    (toco em curto/aberto, configuracao paralelo)."""
    return (1j * b_stub - 1.0) / (1j * b_stub + 1.0)


def gamma_of_reactance(x_stub):
    """Gamma correspondente a uma impedancia puramente imaginaria z = j*x_stub
    (toco em curto/aberto, configuracao serie)."""
    return (1j * x_stub - 1.0) / (1j * x_stub + 1.0)


def clockwise_angle_diff(from_deg, to_deg):
    """Diferenca angular no sentido horario, de from_deg ate to_deg, em graus [0,360)."""
    return (from_deg - to_deg) % 360.0


def short_stub_length_from_susceptance(b_stub):
    """Comprimento (em fracao de lambda) de um toco em curto-circuito que
    fornece a susceptancia normalizada b_stub (usado no passo 4 do toco duplo)."""
    phi = np.angle(gamma_of_susceptance(b_stub))
    return ((-phi) % (2.0 * np.pi)) / (4.0 * np.pi)


# ---------------------------------------------------------------------------
# Casamento por toco duplo: geometria do algoritmo de 4 passos
# ---------------------------------------------------------------------------

def double_stub_forbidden_region(theta):
    """Fronteira da regiao proibida (em termos de condutancia normalizada g),
    para separacao eletrica theta = d/lambda * 4*pi entre os tocos.

    Retorna (r_f, cx_f, g_boundary): raio e centro (no eixo real) do circulo
    que delimita a regiao proibida, e o valor de g a partir do qual Y_L cai
    na regiao proibida (None se r_f for ~0)."""
    cos_t = np.cos(theta)
    r_f = (1.0 - cos_t) / (3.0 - cos_t)
    cx_f = 1.0 - r_f
    g_boundary = None
    if r_f > 1e-6:
        g_boundary = cx_f / (1.0 - cx_f)
    return r_f, cx_f, g_boundary

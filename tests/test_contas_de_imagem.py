"""The arithmetic of the image converter, on small grids of numbers.

No image file and no exam is created here: each case is a handful of numbers typed by hand. The converter
as a whole (reading DICOM and PNG, writing files) is verified with real exams inside the institution.
"""
import numpy as np

from radiobench.imagem import converter as conv


def test_monochrome1_e_invertido_e_monochrome2_nao():
    pixels = np.array([[0.0, 100.0], [4000.0, 4095.0]])
    invertido = conv.corrigir_fotometria(pixels, "MONOCHROME1")
    assert invertido.tolist() == [[4095.0, 3995.0], [95.0, 0.0]]
    assert conv.corrigir_fotometria(pixels, "MONOCHROME2") is pixels
    assert np.array_equal(conv.corrigir_fotometria(invertido, "monochrome1"), pixels)  # twice gives it back


def test_16_bits_preserva_os_valores():
    pixels = np.array([[0.0, 1.0], [4095.0, 65535.0]])
    saida, deslocamento = conv.para_16_bits(pixels)
    assert saida.dtype == np.uint16 and saida.tolist() == pixels.tolist() and deslocamento == 0


def test_16_bits_desloca_valores_negativos_sem_mudar_as_distancias():
    pixels = np.array([[-1000.0, -999.0], [0.0, 3000.0]])
    saida, deslocamento = conv.para_16_bits(pixels)
    assert deslocamento == -1000 and saida.tolist() == [[0, 1], [1000, 4000]]


def test_8_bits_usa_a_faixa_inteira_sem_cortar():
    pixels = np.array([[100.0, 200.0], [300.0, 500.0]])
    assert conv.para_8_bits(pixels).tolist() == [[0, 64], [128, 255]]


def test_8_bits_com_limites_corta_so_o_que_esta_fora():
    pixels = np.array([[0.0, 100.0], [150.0, 1000.0]])
    assert conv.para_8_bits(pixels, 100, 200).tolist() == [[0, 0], [128, 255]]


def test_8_bits_de_imagem_de_um_valor_so_nao_quebra():
    assert conv.para_8_bits(np.full((2, 2), 7.0)).tolist() == [[0, 0], [0, 0]]


def test_percentis_cortam_meio_por_cento_de_cada_lado():
    assert conv.limites_por_percentil(np.arange(1001, dtype=float)) == (5.0, 995.0)


def test_percentis_iguais_voltam_para_a_faixa_inteira():
    # almost every value is the same, so both percentiles coincide: the full range is used instead of dividing by zero
    pixels = np.concatenate([np.full(1000, 500.0), [0.0, 60000.0]])
    assert conv.limites_por_percentil(pixels) == (0.0, 60000.0)


def test_tamanho_nunca_aumenta_e_mantem_a_proporcao():
    assert conv.novo_tamanho(3000, 2400, 0) == (3000, 2400)      # 0 keeps the original
    assert conv.novo_tamanho(3000, 2400, 4000) == (3000, 2400)   # never enlarges
    assert conv.novo_tamanho(3000, 2400, 1500) == (1500, 1200)
    assert conv.novo_tamanho(2400, 3000, 1000) == (800, 1000)


def test_assinatura_muda_com_a_receita(tmp_path):
    a = conv.assinatura([], {"id": "padrao-v1", "janela": "do_exame", "lado_maximo": 0})
    b = conv.assinatura([], {"id": "padrao-v1", "janela": "do_exame", "lado_maximo": 1024})
    assert a != b and a == conv.assinatura([], dict(conv.RECEITA_PADRAO))

"""比較のための現行ルール。"""

import math

from .solver import first_fit


def current_rule(data):
    """納期の早い順に、入れられる一番早い枠へ入れていく。

    Parameters
    ----------
    data : Data
        入力。

    Returns
    -------
    dict
        注文から枠の番号への対応。納期が同じなら受付の順。納期に遅れることも、使える枠の数を
        超えることもある。
    """

    def due(i):
        value = data.orders[i][1]
        return math.inf if value is None else value

    return first_fit(data, sorted(data.orders, key=due))

from obsbox import promeval


def test_promeval_counter_reset(capsys) -> None:
    # Ряд c, шаг 1m: t=0..10m -> 0,10,...,100; t=11..16m -> 0,10,...,50 (сброс счётчика после 100).
    # Окно increase(c[15m]) в момент 15m — (0, 15m]: точки t=1..15m, первое значение 10, последнее 40.
    # Сырая дельта 40-10=30 плюс поправка на сброс +100 (значение перед сбросом) = 130.
    # Охваченный интервал 14m, среднее между точками 1m; до начала окна 1m < 1.1*1m -> экстраполяция
    # до начала окна: 130 * 15/14 = 139.2857..., у нуля счётчик не обрезается (14*10/130 = 1.08m > 1m).
    code = promeval.main(
        ["--series", "c 0+10x10 0+10x5", "--expr", "increase(c[15m])", "--at", "15m"]
    )
    assert code == 0
    assert capsys.readouterr().out == "{} 139.286\n"


def test_promeval_sorted_labels(capsys) -> None:
    code = promeval.main(
        ["--series", 'm{job="b"} 1+0x5', "--series", 'm{job="a",z="1"} 2+0x5',
         "--expr", "m", "--at", "3m"]
    )
    assert code == 0
    assert capsys.readouterr().out == (
        '{__name__="m", job="a", z="1"} 2\n{__name__="m", job="b"} 1\n'
    )


def test_promeval_empty_result(capsys) -> None:
    code = promeval.main(["--series", "c 0+10x10", "--expr", "c > 1000", "--at", "5m"])
    assert code == 0
    assert capsys.readouterr().out == "(пусто)\n"


def test_promeval_bad_expr_exit_1(capsys) -> None:
    code = promeval.main(["--series", "c 0+10x10", "--expr", "rate(c[5m", "--at", "5m"])
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err.strip() != ""

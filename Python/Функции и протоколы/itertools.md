---
title: "Python: itertools"
---

Конспект к собеседованию по модулю `itertools`. Главная его особенность — ленивость: функции модуля принимают итерируемое и возвращают итератор. Отсюда все ловушки: `groupby` без сортировки, исчезающие группы, `tee` и память, элементы, которые съедают `islice`, `zip` и `takewhile`. Отдельно — сколько элементов дают `product`, `permutations` и `combinations`, и как написать `chain`, `islice`, `pairwise` и `groupby` самому.
Рядом: [[Итераторы и генераторы]] (протокол итерации и генераторы) · [[Список, генератор или async-генератор]] · [[Паттерны задач]] (там те же приёмы пишутся руками, без `itertools`).
Разделы: [[#Ленивость и одноразовость]] · [[#Кто съедает элементы]] · [[#chain и chain.from_iterable]] · [[#groupby группирует только соседей]] · [[#tee и память]] · [[#Комбинаторика]] · [[#accumulate, pairwise, batched]] · [[#Бесконечные итераторы]] · [[#Напиши сам]] · [[#Что спросят дальше]]

**Суть.** Каждая функция `itertools` — генератор: принимает итерируемое, возвращает итератор и вычисляет элементы по одному, когда их просят. Поэтому результат одноразовый, ничего не считается заранее, и бесконечные последовательности — норма. Плата — разделяемое состояние: если два потребителя читают один итератор, каждый элемент достаётся только одному из них.

## Ленивость и одноразовость

Функция `itertools` ничего не делает при вызове: она только запоминает аргументы. Работа начинается, когда результат кто-то читает.

```python
from itertools import islice


def source():
    for i in range(5):
        print(f"  выдаю {i}")
        yield i


it = islice(source(), 2)
print("islice создан, источник ещё не тронут")
print(list(it))
print("второй проход:", list(it))
```

```text title="Вывод"
islice создан, источник ещё не тронут
  выдаю 0
  выдаю 1
[0, 1]
второй проход: []
```

Второй проход пустой и без ошибки — это та же ловушка, что у генераторного выражения (раздел «Протокол итерации» заметки [[Итераторы и генераторы]]). Результат `itertools`, который нужен дважды, сохраняют в `list` или создают заново.

## Кто съедает элементы

Функция, которая читает из чужого итератора, забирает элементы у всех остальных его читателей. На собеседовании любят три случая.

**`islice` пропускает, читая.** У итератора нет произвольного доступа, поэтому `islice(it, 3, 5)` вызывает `next` пять раз, и первые три элемента пропадают для всех. Отрицательных индексов `islice` не понимает: для них нужно знать длину.

```python
from itertools import islice

it = iter(range(10))
print(list(islice(it, 3, 5)))
print("дальше в it:", next(it))

try:
    islice(range(10), -1)
except ValueError as e:
    print("ValueError:", e)
```

```text title="Вывод"
[3, 4]
дальше в it: 5
ValueError: Stop argument for islice() must be None or an integer: 0 <= x <= sys.maxsize.
```

**`zip` теряет элемент первого аргумента.** `zip` берёт по элементу из каждого аргумента слева направо. Когда кончается второй, элемент первого уже прочитан и выброшен.

```python
it = iter([1, 2, 3, 4])
print(list(zip(it, [10, 20])))
print("дальше в it:", next(it))  # 3 потерян
```

```text title="Вывод"
[(1, 10), (2, 20)]
дальше в it: 4
```

Тот же `zip` молча обрезает результат по самому короткому аргументу. Если длины обязаны совпадать (суммы и получатели платежей из двух списков), нужен `zip(strict=True)` (с 3.10): он бросает `ValueError`, а не теряет хвост. Хвост с заполнителем — `zip_longest(..., fillvalue=...)`. Тот же случай в рецептах — раздел «zip молча обрезает» заметки [[Список, генератор или async-генератор]].

```python
amounts = [100, 250, 75]
receivers = ["alice", "bob"]

print(list(zip(amounts, receivers)))
try:
    list(zip(amounts, receivers, strict=True))
except ValueError as e:
    print("ValueError:", e)
```

```text title="Вывод"
[(100, 'alice'), (250, 'bob')]
ValueError: zip() argument 2 is shorter than argument 1
```

**`takewhile` съедает первый неподходящий.** Чтобы понять, что пора остановиться, `takewhile` должна прочитать элемент, который условию не подходит. Вернуть его в итератор она не может.

```python
from itertools import takewhile

it = iter([1, 2, 5, 1, 2])
print(list(takewhile(lambda x: x < 3, it)))
print("остаток:", list(it))  # 5 пропал
```

```text title="Вывод"
[1, 2]
остаток: [1, 2]
```

Если граничный элемент нужен, итератор оборачивают в «подглядывающий» (сохраняют прочитанный элемент в переменной) или читают циклом с `break`.

## chain и chain.from_iterable

`chain(a, b, c)` склеивает итерируемые в один поток без копирования. Вариант `chain.from_iterable(xs)` принимает одно итерируемое из итерируемых, и разница не косметическая: `chain(*xs)` распаковывает `xs` целиком при вызове, а `from_iterable` берёт следующую часть, только когда кончилась предыдущая.

```python
from itertools import chain, islice


def pages():
    n = 0
    while True:  # бесконечная выдача страниц API
        print(f"  загружаю страницу {n}")
        yield [f"p{n}-a", f"p{n}-b"]
        n += 1


print(list(islice(chain.from_iterable(pages()), 3)))
# chain(*pages()) повис бы: распаковка бесконечного генератора
```

```text title="Вывод"
  загружаю страницу 0
  загружаю страницу 1
['p0-a', 'p0-b', 'p1-a']
```

На собеседовании это вопрос «как развернуть список списков»: `list(chain.from_iterable(rows))` — линейное время. `sum(rows, [])` даёт тот же результат, но на каждом шаге копирует накопленный список, и время растёт квадратично.

## groupby группирует только соседей

`groupby` не собирает одинаковые ключи по всей последовательности, как `GROUP BY` в SQL. Она режет поток там, где ключ меняется. Несортированный вход даёт несколько групп с одним ключом.

```python
from itertools import groupby

payments = [
    ("2026-12-01", 100),
    ("2026-12-02", 40),
    ("2026-12-01", 60),
]
for day, group in groupby(payments, key=lambda p: p[0]):
    print(day, sum(amount for _, amount in group))
```

```text title="Вывод"
2026-12-01 100
2026-12-02 40
2026-12-01 60
```

Исправление — сортировать по тому же ключу перед группировкой. Это `O(n log n)`; если нужен только итог по ключу и порядок не важен, словарь-счётчик за один проход быстрее.

```python
from itertools import groupby

payments = [
    ("2026-12-01", 100),
    ("2026-12-02", 40),
    ("2026-12-01", 60),
]
day = lambda p: p[0]
for d, group in groupby(sorted(payments, key=day), key=day):
    print(d, sum(amount for _, amount in group))
```

```text title="Вывод"
2026-12-01 160
2026-12-02 40
```

Вторая ловушка: группа — не список, а ленивое представление над тем же итератором. Когда `groupby` переходит к следующему ключу, предыдущая группа становится пустой. Поэтому `list(groupby(...))` теряет содержимое всех групп.

```python
from itertools import groupby

groups = list(groupby("aabbba"))
print([(k, list(g)) for k, g in groups])

print([(k, list(g)) for k, g in groupby("aabbba")])
```

```text title="Вывод"
[('a', []), ('b', []), ('a', [])]
[('a', ['a', 'a']), ('b', ['b', 'b', 'b']), ('a', ['a'])]
```

Группу нужно прочитать (или сохранить в `list`) до перехода к следующей. Это прямо сказано в документации `groupby`: источник общий, и после продвижения объекта `groupby` прежняя группа больше не видна.

## tee и память

`tee(it, n)` делает из одного итератора `n` независимых. Устроено это через общий буфер: элемент хранится, пока его не прочитали все копии. Если одна копия ушла вперёд, а другая стоит, в буфере оказывается всё пройденное.

```python
import tracemalloc
from itertools import tee

tracemalloc.start()
fast, slow = tee(iter(range(1_000_000)))
for _ in fast:
    pass
print(f"fast прочитан, slow стоит: {tracemalloc.get_traced_memory()[0] / 2**20:.0f} МиБ")
for _ in slow:
    pass
print(f"slow догнал: {tracemalloc.get_traced_memory()[0] / 2**20:.0f} МиБ")
```

```text title="Вывод"
fast прочитан, slow стоит: 39 МиБ
slow догнал: 0 МиБ
```

Точное число зависит от версии и платформы; на 3.12 и 3.15 оно одинаковое. Примерно столько же (38 МиБ) занимает `list(range(1_000_000))`: ссылки плюс сами объекты `int`. Отсюда совет из документации: если одна копия прочитает почти всё раньше, чем начнёт другая, `list()` проще и быстрее. `tee` выгоден, когда копии идут почти вровень (скользящее сравнение соседних элементов).

Исходный итератор после `tee` трогать нельзя: копии читают из него же и не узнают, что он сдвинулся. Элемент, прочитанный мимо `tee`, пропадает у обеих копий.

```python
from itertools import tee

src = iter([1, 2, 3, 4])
a, b = tee(src)
next(src)  # кто-то читает исходный итератор
print(list(a), list(b))
```

```text title="Вывод"
[2, 3, 4] [2, 3, 4]
```

## Комбинаторика

Четыре функции перебора отличаются тем, важен ли порядок и можно ли повторять элемент. Число результатов растёт быстро, поэтому на собеседовании спрашивают и формулу.

| Функция | Порядок важен | Повторы | Сколько элементов | n=4, r=2 |
|---|---|---|---|---|
| `product(xs, repeat=r)` | да | да | `n**r` | 16 |
| `permutations(xs, r)` | да | нет | `n! / (n-r)!` | 12 |
| `combinations(xs, r)` | нет | нет | `C(n, r)` | 6 |
| `combinations_with_replacement(xs, r)` | нет | да | `C(n+r-1, r)` | 10 |

```python
from itertools import combinations, combinations_with_replacement, permutations, product

xs = "abcd"
print(len(list(product(xs, repeat=2))))
print(len(list(permutations(xs, 2))))
print(len(list(combinations(xs, 2))))
print(len(list(combinations_with_replacement(xs, 2))))
print(list(combinations("abc", 2)))
```

```text title="Вывод"
16
12
6
10
[('a', 'b'), ('a', 'c'), ('b', 'c')]
```

Что ещё нужно помнить:

- Результаты идут в лексикографическом порядке позиций входа, а не значений: если вход не отсортирован, не отсортирован и выход.
- Уникальность определяется по позиции, а не по значению: `permutations("aab")` выдаёт одинаковые кортежи. Нужны уникальные — `set(...)` или свой перебор с пропуском дублей.
- `product(a, b)` — это вложенные циклы, правый аргумент меняется быстрее. Перед стартом `product` целиком читает входы в кортежи, так что бесконечный итератор в него передавать нельзя.

## accumulate, pairwise, batched

`accumulate(xs, func=operator.add, initial=None)` отдаёт промежуточные итоги: префиксные суммы, бегущий максимум, остаток на счёте после каждой операции. С `initial` результат на один элемент длиннее.

`pairwise(xs)` (с 3.10) отдаёт соседние пары — интервалы между событиями. `batched(xs, n)` (с 3.12) режет поток на кортежи по `n`, последний может быть короче; с `strict=True` (с 3.13) короткий хвост — ошибка.

```python
import operator
from itertools import accumulate, batched, pairwise

operations = [100, -30, -50, 200]
print(list(accumulate(operations, initial=0)))      # остаток после каждой операции
print(list(accumulate([3, 1, 4, 1, 5], max)))       # бегущий максимум
print(list(accumulate([1, 2, 3, 4], operator.mul))) # факториалы

events = [0, 15, 17, 60]  # секунды с начала сессии
print([b - a for a, b in pairwise(events)])

ids = range(7)
for batch in batched(ids, 3):  # отправка пачками по 3
    print(batch)
```

```text title="Вывод"
[0, 100, 70, 20, 220]
[3, 3, 4, 4, 5]
[1, 2, 6, 24]
[15, 2, 43]
(0, 1, 2)
(3, 4, 5)
(6,)
```

На 3.12 `batched` уже есть, а `batched(ids, 3, strict=True)` падает с `TypeError`: параметр `strict` добавлен в 3.13. На 3.11 и раньше `batched` пишут сами через `islice` (раздел «Пакеты через batched» заметки [[Список, генератор или async-генератор]]).

## Бесконечные итераторы

`count(start, step)`, `cycle(xs)` и `repeat(x)` без `times` не кончаются. Их всегда чем-то ограничивают: `zip` с конечным, `islice`, `takewhile` или `break`. `list(count())` съест всю память.

```python
from itertools import count, cycle, islice, repeat

print(list(zip(count(1), ["a", "b", "c"])))  # нумерация, как enumerate(xs, 1)
workers = cycle(["w1", "w2", "w3"])           # раздача по кругу
print([next(workers) for _ in range(5)])
print(list(islice(count(0, 0.5), 4)))
print(list(map(pow, range(5), repeat(2))))    # постоянный аргумент для map
```

```text title="Вывод"
[(1, 'a'), (2, 'b'), (3, 'c')]
['w1', 'w2', 'w3', 'w1', 'w2']
[0, 0.5, 1.0, 1.5]
[0, 1, 4, 9, 16]
```

`cycle` держит в памяти копию всего, что прочитал на первом круге: после этого исходный итератор ему не нужен.

## Напиши сам

На собеседовании часто просят написать функцию `itertools` без неё. Всё пишется генераторами в несколько строк, и проверка — сравнение с оригиналом.

```python
from itertools import chain, groupby, islice, pairwise


def my_chain(*iterables):
    for it in iterables:
        yield from it


def my_islice(iterable, stop):
    if stop <= 0:
        return
    for i, x in enumerate(iterable, 1):
        yield x
        if i == stop:
            return  # не читаем лишний элемент


def my_pairwise(iterable):
    it = iter(iterable)
    prev = next(it, None)
    for x in it:
        yield prev, x
        prev = x


def my_groupby(iterable, key=None):
    key = key or (lambda x: x)
    current_key, group = None, []
    for x in iterable:
        k = key(x)
        if group and not (k is current_key or k == current_key):
            yield current_key, group
            group = []
        current_key = k
        group.append(x)
    if group:
        yield current_key, group


data = [1, 1, 2, 3, 3, 3, 1]
assert list(my_chain("ab", [1], ())) == list(chain("ab", [1], ()))
assert list(my_islice(range(10), 3)) == list(islice(range(10), 3))
assert list(my_islice(range(2), 5)) == list(islice(range(2), 5))
assert list(my_pairwise(data)) == list(pairwise(data))
assert list(my_pairwise([])) == list(pairwise([]))
assert list(my_groupby(data)) == [(k, list(g)) for k, g in groupby(data)]
nan = float("nan")
assert list(my_groupby([nan, nan])) == [(k, list(g)) for k, g in groupby([nan, nan])]

it = iter(range(10))
list(my_islice(it, 3))
assert next(it) == 3  # как и islice, не съели четвёртый элемент
print("ok")
```

```text title="Вывод"
ok
```

Тонкие места, которые проверяют:

- `my_islice` останавливается сразу после `stop`-го элемента. Если проверять `i > stop` перед `yield`, функция прочитает лишний элемент из чужого итератора, а настоящая `islice` так не делает.
- `my_pairwise` на пустом входе ничего не отдаёт. `next(it)` без значения по умолчанию бросил бы `StopIteration` внутри генератора, а с 3.7 это превращается в `RuntimeError` (PEP 479).
- `my_groupby` копит группу в список, поэтому у неё нет ловушки с пустыми группами, но и памяти она берёт на самую длинную группу. Настоящая `groupby` отдаёт ленивую группу и списка не строит.
- Ключи сравниваются как в `groupby`: сначала `is`, потом `==`. Только `!=` разбил бы `[nan, nan]` на две группы, потому что `nan != nan`, а `groupby` (на C) считает объект равным самому себе — отсюда проверка с `nan` в блоке.
- Признак «группы ещё нет» — пустой `group`, а не значение `current_key`. Поэтому ключ `None` у первого элемента ничему не мешает, и отдельная метка не нужна.

## Что спросят дальше

- **Почему `itertools` быстрее эквивалентного генератора?** Функции написаны на C: цикл и вызовы `next` идут без интерпретатора байткода. Разница заметна на простых шагах; если в цикле тяжёлая работа, выигрыша почти нет.
- **Как прочитать файл кусками по N строк?** `batched(f, n)` с 3.12, раньше `iter(lambda: list(islice(f, n)), [])`. Файл — итератор, поэтому каждая пачка продолжает с места, где остановилась предыдущая.
- **Как взять последние N элементов потока?** Не `itertools`: `collections.deque(it, maxlen=n)` — память `O(n)`, один проход.
- **Можно ли передать итератор из `itertools` в другой поток?** Читать один итератор из нескольких потоков без блокировки нельзя: `tee`-копии и генераторы не потокобезопасны, документация `tee` предупреждает об этом отдельно. Генератор, который уже выполняется в одном потоке, при `next` из другого бросает `ValueError: generator already executing`.
- **Где рецепты?** В документации модуля есть раздел «Itertools Recipes»: `take`, `sliding_window`, `roundrobin`, `unique_everseen` и другие. Готовые реализации собраны в пакете `more-itertools`.
- **А в алгоритмах?** В шаблонах [[Паттерны задач]] `itertools` намеренно не используется: на олимпиаде и на собеседовании по алгоритмам проверяют сам приём. Скользящее окно — [[Скользящее окно]], префиксные суммы вместо `accumulate` — [[Префиксный массив]], перебор вместо `permutations` и `combinations` — [[Перебор комбинаций]].

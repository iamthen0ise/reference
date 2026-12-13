---
title: "Python: functools и operator"
---

Конспект к собеседованию по `functools` и `operator`: функции, которые принимают и возвращают функции. `cache` против `lru_cache` и утечка памяти, когда кэш стоит на методе. `cached_property` и `__slots__`, `partial` против `lambda`, `reduce`, `total_ordering`, `singledispatch`. Из `operator` — `itemgetter`, `attrgetter` и `methodcaller` против `lambda` и сортировка по нескольким ключам в разные стороны.
Рядом: [[Декораторы]] (`wraps` и устройство обёрток) · [[itertools]] · [[Области видимости и замыкания]] (позднее связывание) · [[Атрибуты и дескрипторы]] (`cached_property` как дескриптор) · [[Починка декораторов]].
Разделы: [[#cache и lru_cache]] · [[#lru_cache на методе держит объект]] · [[#cached_property]] · [[#partial против lambda]] · [[#reduce]] · [[#total_ordering]] · [[#singledispatch]] · [[#wraps]] · [[#itemgetter, attrgetter, methodcaller]] · [[#Сортировка по нескольким ключам]] · [[#Что спросят дальше]]

**Суть.** `functools` — инструменты над функциями: запомнить результат (`cache`), заранее подставить аргументы (`partial`), свернуть последовательность (`reduce`), выбрать реализацию по типу аргумента (`singledispatch`), достроить сравнения (`total_ordering`). `operator` — те же операторы языка, только в виде функций: `operator.add` вместо `lambda a, b: a + b`, `itemgetter(1)` вместо `lambda x: x[1]`. Их передают туда, где ждут функцию: в `sorted`, `max`, `reduce`, `map`.

## cache и lru_cache

`lru_cache(maxsize=128)` запоминает результаты по аргументам и вытесняет давно не использованные, когда записей больше `maxsize`. `cache` (с 3.9) — то же самое без ограничения, `lru_cache(maxsize=None)`: быстрее, но растёт без предела. Ключ кэша строится из аргументов, поэтому они обязаны быть хэшируемыми.

```python
from functools import cache, lru_cache


@lru_cache(maxsize=2)
def rate(currency):
    print(f"  запрос курса {currency}")
    return {"USD": 1.0, "EUR": 1.08, "AED": 0.27}[currency]


rate("USD")
rate("USD")
rate("EUR")
rate("AED")  # вытесняет USD: он давно не запрашивался
rate("USD")
print(rate.cache_info())


@cache
def total(amounts):
    return sum(amounts)


try:
    total([100, 200])
except TypeError as e:
    print("TypeError:", e)
print(total((100, 200)))
```

```text title="Вывод"
  запрос курса USD
  запрос курса EUR
  запрос курса AED
  запрос курса USD
CacheInfo(hits=1, misses=4, maxsize=2, currsize=2)
TypeError: unhashable type: 'list'
300
```

Что ещё нужно знать:

- `cache_clear()` сбрасывает кэш целиком; удалить одну запись нельзя.
- `typed=True` кэширует `f(1)` и `f(1.0)` раздельно; по умолчанию они дают один ключ, потому что `1 == 1.0` и хэши равны.
- Кэш потокобезопасен в том смысле, что его структура не ломается при одновременных вызовах. Но если два потока одновременно спросят ещё не закэшированный ключ, функция выполнится дважды — так прямо сказано в документации.
- Кэш отдаёт **тот же объект**, а не копию. Если функция возвращает список, а вызывающий его меняет, следующий вызов вернёт испорченный результат.

```python
from functools import cache


@cache
def allowed_currencies(merchant_id):
    return ["USD", "EUR"]


codes = allowed_currencies(1)
codes.append("RUB")  # вызывающий «дополнил» свой список
print(allowed_currencies(1))
```

```text title="Вывод"
['USD', 'EUR', 'RUB']
```

Из кэшируемой функции возвращают неизменяемое: `tuple`, `frozenset`, замороженный dataclass.

## lru_cache на методе держит объект

`@lru_cache` над методом кэширует вызов функции `rate(self, currency)`, и `self` попадает в ключ. Кэш один на класс и живёт, пока жив класс, поэтому каждый объект, у которого хоть раз вызвали метод, остаётся в памяти навсегда. Заодно кэш делится между всеми экземплярами, и `maxsize` считается на всех. Линтер ruff ловит такой кэш правилом B019.

```python
import gc
import weakref
from functools import lru_cache


class RateProvider:
    @lru_cache(maxsize=None)
    def rate(self, currency):
        return 1.0


p = RateProvider()
p.rate("USD")
ref = weakref.ref(p)
del p
gc.collect()
print("объект жив:", ref() is not None)
print(RateProvider.rate.cache_info())
```

```text title="Вывод"
объект жив: True
CacheInfo(hits=0, misses=1, maxsize=None, currsize=1)
```

Исправлений три, по ситуации:

- кэш на экземпляре: обернуть метод в `lru_cache` в `__init__`, тогда кэш умирает вместе с объектом;
- метод без аргументов — `cached_property` (следующий раздел);
- кэш вне класса — функция модуля, в ключе которой только простые аргументы, без `self`.

```python
import gc
import weakref
from functools import lru_cache


class RateProvider:
    def __init__(self):
        self.rate = lru_cache(maxsize=128)(self._rate)

    def _rate(self, currency):
        return 1.0


p = RateProvider()
p.rate("USD")
ref = weakref.ref(p)
del p
gc.collect()
print("объект жив:", ref() is not None)
```

```text title="Вывод"
объект жив: False
```

Объект и его кэш ссылаются друг на друга (кэш держит связанный метод, а тот — `self`). Такой цикл собирает циклический сборщик мусора, поэтому в примере нужен `gc.collect()`; без него объект проживёт до следующей сборки. Подробнее — [[Память и сборка мусора]].

## cached_property

`cached_property` вычисляет значение при первом обращении и кладёт его в `__dict__` экземпляра под тем же именем. Дальше атрибут находится в `__dict__` раньше, чем дескриптор класса, и функция больше не вызывается. Это работает, потому что `cached_property` — дескриптор без `__set__` (раздел «Как Python ищет атрибут» заметки [[Атрибуты и дескрипторы]]). Сбросить значение — `del obj.attr`.

```python
from functools import cached_property


class Report:
    def __init__(self, payments):
        self.payments = payments

    @cached_property
    def total(self):
        print("  считаю total")
        return sum(self.payments)


r = Report([100, 200])
print(r.total, r.total)
print(r.__dict__)
r.payments.append(50)
print(r.total)  # устарело: кэш не знает об изменении
del r.total
print(r.total)
```

```text title="Вывод"
  считаю total
300 300
{'payments': [100, 200], 'total': 300}
300
  считаю total
350
```

Отличия от `property` поверх `lru_cache`: значение живёт в объекте и умирает вместе с ним, утечки из прошлого раздела нет; атрибут можно перезаписать присваиванием. Ограничения:

- нужен `__dict__`, поэтому с `__slots__` без `__dict__` не работает;
- до 3.12 внутри была блокировка, чтобы в нескольких потоках функция выполнилась один раз. Блокировка была одна на свойство, а не на экземпляр, и потоки ждали друг друга на разных объектах; в 3.12 её убрали (документация `functools`, «Changed in version 3.12»). Теперь при гонке функция может выполниться дважды.

```python
from functools import cached_property


class Point:
    __slots__ = ("x", "y")

    def __init__(self, x, y):
        self.x, self.y = x, y

    @cached_property
    def norm(self):
        return (self.x**2 + self.y**2) ** 0.5


try:
    Point(3, 4).norm
except TypeError as e:
    print("TypeError:", e)
```

```text title="Вывод"
TypeError: No '__dict__' attribute on 'Point' instance to cache 'norm' property.
```

## partial против lambda

`partial(f, *args, **kwargs)` возвращает вызываемый объект, который подставляет заранее заданные аргументы. Внешне это похоже на `lambda`, но аргументы `partial` вычисляются сразу, а `lambda` смотрит на переменную в момент вызова. В цикле это разница между правильным и неправильным результатом (позднее связывание — раздел «Позднее связывание» заметки [[Области видимости и замыкания]]).

```python
from functools import partial


def notify(user):
    return f"письмо для {user}"


users = ["alice", "bob", "carol"]
by_lambda = [lambda: notify(u) for u in users]
by_partial = [partial(notify, u) for u in users]

print([f() for f in by_lambda])
print([f() for f in by_partial])

p = by_partial[0]
print(p.func.__name__, p.args, p.keywords)
```

```text title="Вывод"
['письмо для carol', 'письмо для carol', 'письмо для carol']
['письмо для alice', 'письмо для bob', 'письмо для carol']
notify ('alice',) {}
```

Ещё отличия: у `partial` видны `func`, `args` и `keywords` (удобно в логах и отладке), и он сериализуется `pickle`, если сериализуется сама функция. Поэтому его, а не `lambda`, передают в `ProcessPoolExecutor` и `multiprocessing` (заметка [[Потоки и процессы]]).

`partial` подставляет позиционные аргументы только слева. С 3.14 пропуск в середине задаёт `functools.Placeholder`:

```python
from functools import Placeholder, partial

to_snake = partial(str.replace, Placeholder, " ", "_")
print(to_snake("payment intent created"))
```

```text title="Вывод"
payment_intent_created
```

На 3.13 и раньше этот блок падает с `ImportError`: `Placeholder` появился в 3.14 («What's New in Python 3.14», раздел functools).

## reduce

`reduce(f, xs, initial)` сворачивает последовательность слева направо: `f(f(f(initial, x0), x1), x2)`. Без `initial` первым аккумулятором становится первый элемент, а на пустой последовательности `reduce` падает.

```python
import operator
from functools import reduce

print(reduce(operator.mul, [1, 2, 3, 4]))
print(reduce(operator.mul, [], 1))
try:
    reduce(operator.mul, [])
except TypeError as e:
    print("TypeError:", e)

limits = [{"USD": 100}, {"EUR": 50}, {"USD": 70}]
print(reduce(operator.or_, limits, {}))  # слияние словарей, правый побеждает
```

```text title="Вывод"
24
1
TypeError: reduce() of empty iterable with no initial value
{'USD': 70, 'EUR': 50}
```

С 3.14 `initial` можно передать по имени: `reduce(operator.mul, [], initial=1)`. На 3.12 и 3.13 это `TypeError`. Для суммы, произведения, «есть ли хоть один» есть готовые `sum`, `math.prod`, `any` и `all`: они понятнее `reduce`. Гвидо ван Россум потому и убрал `reduce` из встроенных функций в Python 3.

## total_ordering

Декоратор класса `total_ordering` достраивает недостающие сравнения из `__eq__` и одного из `__lt__`, `__le__`, `__gt__`, `__ge__`. Если сравнивать с чужим типом нельзя, метод возвращает `NotImplemented`, а не `False`: тогда Python попробует отражённую операцию и в итоге бросит `TypeError`.

```python
from functools import total_ordering


@total_ordering
class Version:
    def __init__(self, major, minor):
        self.major, self.minor = major, minor

    def _key(self):
        return (self.major, self.minor)

    def __eq__(self, other):
        if not isinstance(other, Version):
            return NotImplemented
        return self._key() == other._key()

    def __lt__(self, other):
        if not isinstance(other, Version):
            return NotImplemented
        return self._key() < other._key()


print(Version(1, 2) >= Version(1, 10), Version(2, 0) > Version(1, 9))
try:
    Version(1, 0) < "1.0"
except TypeError as e:
    print("TypeError:", e)
```

```text title="Вывод"
False True
TypeError: '<' not supported between instances of 'Version' and 'str'
```

Достроенные методы вызывают ваши через лишний уровень, поэтому медленнее написанных руками. Если сравнение — это просто порядок полей, проще `@dataclass(order=True)` (заметка [[Типизация и модели данных]]).

## singledispatch

`singledispatch` превращает функцию в обобщённую: реализация выбирается по типу **первого** аргумента. Регистрируют её через `register`, тип берётся из аннотации. Выбор идёт по MRO типа, поэтому `bool` попадёт в реализацию для `int`, если для `bool` нет своей.

```python
from decimal import Decimal
from functools import singledispatch, singledispatchmethod


@singledispatch
def to_minor_units(amount):
    raise TypeError(f"не умею {type(amount).__name__}")


@to_minor_units.register
def _(amount: int):
    return amount * 100


@to_minor_units.register
def _(amount: Decimal):
    return int(amount * 100)


@to_minor_units.register
def _(amount: str):
    return to_minor_units(Decimal(amount))


print(to_minor_units(5), to_minor_units(Decimal("12.34")), to_minor_units("0.5"))
print(to_minor_units(True))  # bool — подкласс int
try:
    to_minor_units(1.5)
except TypeError as e:
    print("TypeError:", e)


class Formatter:
    @singledispatchmethod
    def fmt(self, value):
        return str(value)

    @fmt.register
    def _(self, value: Decimal):
        return f"{value:.2f}"


print(Formatter().fmt(Decimal("7.5")), Formatter().fmt(7))
```

```text title="Вывод"
500 1234 50
100
TypeError: не умею float
7.50 7
```

Для метода обычный `singledispatch` не подходит: первым аргументом идёт `self`, и выбор шёл бы по классу объекта. Поэтому есть `singledispatchmethod` (с 3.8), он смотрит на первый аргумент после `self`.

## wraps

`wraps` копирует в обёртку декоратора имя, документацию, аннотации и ставит `__wrapped__` на исходную функцию. Без него обёртка называется `wrapper`, и ломаются логи, документация API, `inspect.signature`. Разобрано подробно в разделе «Наивный декоратор и functools.wraps» заметки [[Декораторы]], а что ломается без `wraps` в реальном коде — в [[Починка декораторов]].

## itemgetter, attrgetter, methodcaller

Три фабрики функций доступа:

- `itemgetter(k)` — `lambda x: x[k]`; с несколькими ключами `itemgetter(k1, k2)` возвращает **кортеж**;
- `attrgetter("a.b")` — `lambda x: x.a.b`, умеет вложенные атрибуты через точку;
- `methodcaller("m", *args)` — `lambda x: x.m(*args)`.

```python
import pickle
from collections import namedtuple
from operator import attrgetter, itemgetter, methodcaller

row = ("p-1", 250, "USD")
print(itemgetter(1)(row), itemgetter(1, 2)(row))

Merchant = namedtuple("Merchant", "name country")
Payment = namedtuple("Payment", "id merchant")
p = Payment("p-1", Merchant("shop", "AE"))
print(attrgetter("merchant.country")(p))

print(list(map(methodcaller("strip", "/"), ["/api/", "/pay/"])))

print(len(pickle.dumps(itemgetter(1))) > 0)
try:
    pickle.dumps(lambda x: x[1])
except pickle.PicklingError as e:
    print("PicklingError")
```

```text title="Вывод"
250 (250, 'USD')
AE
['api', 'pay']
True
PicklingError
```

Чем они лучше `lambda`:

- **сериализуются `pickle`**, поэтому их можно передать в другой процесс (у `lambda` нет имени, по которому её найти);
- **немного быстрее**: вызов идёт без кадра интерпретатора. Выигрыш виден только на очень частых вызовах, например в ключе сортировки большого списка;
- **читаются как намерение**: `key=itemgetter("amount")` не нужно разбирать.

```python
import operator
import random
import timeit

random.seed(1)
data = [(random.random(), i) for i in range(100_000)]
t_getter = min(timeit.repeat(lambda: sorted(data, key=operator.itemgetter(0)), number=10, repeat=5))
t_lambda = min(timeit.repeat(lambda: sorted(data, key=lambda p: p[0]), number=10, repeat=5))
print(f"itemgetter быстрее lambda в {t_lambda / t_getter:.1f} раза")
```

```text title="Вывод"
itemgetter быстрее lambda в 1.2 раза
```

Число плавает от запуска к запуску и от версии к версии, порядок — единицы и десятки процентов. Основное время сортировки уходит на сравнения, а не на вызов ключа, поэтому выбирать `itemgetter` ради скорости не стоит; ради `pickle` и читаемости — стоит.

## Сортировка по нескольким ключам

Задача: платежи по сумме по убыванию, при равной сумме — по времени по возрастанию. Для чисел работает ключ с минусом, `key=lambda p: (-p.amount, p.created)`, но строку или дату так не развернёшь. Общий приём — несколько сортировок подряд, от младшего ключа к старшему. Он работает потому, что сортировка в Python устойчивая: при равенстве ключей элементы сохраняют прежний порядок.

```python
from collections import namedtuple
from operator import attrgetter

Payment = namedtuple("Payment", "id amount created")
payments = [
    Payment("p1", 100, "10:05"),
    Payment("p2", 250, "10:01"),
    Payment("p3", 100, "10:00"),
    Payment("p4", 250, "10:03"),
]

payments.sort(key=attrgetter("created"))               # младший ключ
payments.sort(key=attrgetter("amount"), reverse=True)  # старший ключ
print([p.id for p in payments])

print([p.id for p in sorted(payments, key=attrgetter("amount", "created"))])  # оба по возрастанию
```

```text title="Вывод"
['p2', 'p4', 'p3', 'p1']
['p3', 'p1', 'p2', 'p4']
```

`reverse=True` тоже сохраняет устойчивость: равные элементы не переворачиваются. Две сортировки по `O(n log n)` — это всё ещё `O(n log n)`, а на почти упорядоченных данных Timsort вторую делает быстро ([[Сортировки для эрудиции]]).

## Что спросят дальше

- **Как сбросить кэш у одного аргумента?** Никак: только `cache_clear()` целиком. Нужен TTL или точечная инвалидация — свой кэш на словаре или внешний кэш (заметка [[Кэширование в Redis]]).
- **Почему `lru_cache` на `async def` не работает как ожидают?** Кэшируется корутина, а не результат: второй `await` того же объекта падает с `RuntimeError: cannot reuse already awaited coroutine`. Для async нужен свой кэш результатов или `async-lru`.
- **Что изменилось с `partial` в 3.14?** `partial` стал дескриптором метода: присвоенный атрибуту класса, он связывается с экземпляром, как обычная функция, и получает `self` следующим позиционным аргументом. Чтобы сохранить старое поведение, его оборачивают в `staticmethod` («What's New in Python 3.14»).
- **Чем `cmp_to_key` отличается от `key`?** Превращает старую функцию сравнения `cmp(a, b) -> -1/0/1` в ключ. Нужен, когда порядок не выражается ключом, например «конкатенация даёт большее число». В шаблонах [[Паттерны задач]] его намеренно не используют и пишут сравнение сами.
- **`operator.add` или `int.__add__`?** `operator.add` работает для любых типов и учитывает отражённый `__radd__`; `int.__add__(1, 1.5)` вернёт `NotImplemented`.
- **Зачем `operator.index` и `operator.length_hint`?** Первый требует целое без потерь (`__index__`): так проверяют индексы. Второй даёт оценку длины итератора без его чтения, ею пользуется, например, `list()`, чтобы заранее выделить память.

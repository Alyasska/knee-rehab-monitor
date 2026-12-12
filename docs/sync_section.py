"""Writes the section "Clock synchronisation of the two modules" of README.md and README.ru.md from results/imu_sync.json,
so the numbers in the text cannot drift from the results.    python docs/sync_section.py"""
import json, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
d = {(x["scenario"], x["method"], x["gyro_bias_learned"], x["lever_m"], x["minutes_on"]): x for x in json.load(open(ROOT / "results/imu_sync.json"))["rows"]}
KEYS = [("once", False, 0.14, 30), ("arrival", False, 0.14, 30), ("map", False, 0.14, 30), ("map", True, 0.14, 30), ("synced", True, 0.14, 30)]
LAB = dict(en=["Free-running clocks, one time stamp at connection", "Arrival-time stamping", "Sample-index mapping (minimum-delay envelope, linear drift fit)",
               "+ gyroscope bias estimation at rest", "+ two-way link-delay measurement (used)"],
           ru=["Свободный ход часов, одна метка времени при подключении", "Метка по времени прихода пакета", "Отображение номера отсчёта (огибающая минимальных задержек, линейная оценка ухода)",
               "+ оценка смещения нуля гироскопа в покое", "+ двусторонний замер задержки канала (принято)"])

def table(lang):
    out = []
    for lab, key in zip(LAB[lang], KEYS):
        a, b = d[("seated",) + key], d[("both",) + key]
        c = [lab, f"{a['jitter_ms_sd']}", f"{a['skew_ms_median']:.1f}", f"{a['rmse_deg_median']} / {a['rmse_deg_worst']}", f"{b['rmse_deg_median']} / {b['rmse_deg_worst']}", f"{a['max_deg_median']} / {b['max_deg_median']}"]
        if key == KEYS[-1]:
            c = [f"**{x}**" for x in c]
        out.append("| " + " | ".join(c) + " |")
    return "\n".join(out)

S = lambda sc, k: d[(sc,) + k]
on, m0, m1, sy = (S("seated", k) for k in (KEYS[0], KEYS[2], KEYS[3], KEYS[4]))
b0, b1, by = (S("both", k) for k in (KEYS[2], KEYS[3], KEYS[4]))
r0m, r0s = d[("both", "map", True, 0.0, 30)], d[("both", "synced", True, 0.0, 30)]
s0m, s0s = d[("seated", "map", True, 0.0, 30)], d[("seated", "synced", True, 0.0, 30)]
worst = max(sy["max_deg_worst"], by["max_deg_worst"])

EN = f"""## Clock synchronisation of the two modules
The modules are not wired together; each has its own oscillator and its own Bluetooth LE link. Clock drift, connection-interval
latency, retransmissions and packet loss are simulated in `monitor/imu.py`.

| Where | Processing |
|---|---|
| Module | segment tilt from a complementary filter (gyroscope + accelerometer, time constant 0.5 s), gyroscope bias (zero-rate offset) estimated at rest; one tilt value per sample is transmitted with its sample index |
| Tablet | clock offset and drift of each module from the minimum-delay envelope of packet arrival times (2 s windows; drift fitted once 60 s of data are available); minimum link delay from a two-way (NTP-style) request-response exchange every 2 s; knee flexion = thigh tilt - shank tilt on the common time base |

Test: the goniometer angle of the 21 seated-extension recordings drives two simulated IMUs, once as recorded (thigh at rest, shank
moving) and once with both segments moving (thigh at 60 % of the knee angle, lagging by 0.15 s). The modules have been connected for
30 minutes before each recording. Error is taken against the reference angle at the time each method assigns to its samples; no time
shift is fitted.

| Time-stamping method | Timing jitter, ms (SD) | Inter-module skew, ms | Knee-angle RMSE, seated, deg (median / worst record) | Knee-angle RMSE, both segments moving, deg | Peak error, deg (median record: seated / both) |
|---|---|---|---|---|---|
{table("en")}

The first three rows are without gyroscope bias estimation. Jitter is the larger of the two modules; skew and jitter are against the
simulation's true sample times.

Findings:
- Free-running clocks diverge by {on['skew_ms_median']:.0f} ms in 30 minutes (set drift: +35 and -30 ppm), which gives several degrees of angle error
  during movement. Arrival-time stamping has no drift but carries the full link jitter. Sample-index mapping removes both; the drift
  estimates are {sy['drift_ppm_est'][0]} and {sy['drift_ppm_est'][1]} ppm of the tablet-time correction (true values -35 and +30).
- Bias estimation at rest reduces the mean angle error from {m0['mean_deg_median']} to {m1['mean_deg_median']} deg in the seated exercise, where the leg rests between
  repetitions. With both segments moving continuously there are few rest intervals and the gain is small ({b0['mean_deg_median']} to {b1['mean_deg_median']} deg). The bias
  itself (0.6 deg/s) is a simulation assumption.
- The two-way exchange reduces the inter-module skew from {m1['skew_ms_median']:.0f} to {sy['skew_ms_median']} ms and the absolute timing error from {m1['time_error_ms'][0]} / {m1['time_error_ms'][1]} ms
  to {sy['time_error_ms'][0]} / {sy['time_error_ms'][1]} ms (thigh / shank). The residual is half the uplink-downlink asymmetry (assumed 4 and 6 ms).
- Correct timing does not reduce the angle error in this model ({b1['rmse_deg_median']} to {by['rmse_deg_median']} deg RMSE with both segments moving). Cause: the
  accelerometer also measures the tangential acceleration of the module on its lever arm (0.14 m from the joint axis), which makes the
  complementary-filter output lead the true tilt; the uncorrected link delay happened to cancel part of that lead. With the lever-arm
  term switched off, the same timing correction reduces the SD of the angle error from {r0m['sd_deg_median']} to {r0s['sd_deg_median']} deg (both segments) and from
  {s0m['sd_deg_median']} to {s0s['sd_deg_median']} deg (seated). The remaining error is therefore an orientation-filter error, to be addressed by lever-arm compensation
  or a longer filter time constant, not a synchronisation error. The measured delay is kept because EMG and motion must share a true
  time base.
- Peak error in any record: {worst} deg, at a fast reversal (angular acceleration above 1600 deg/s2).
- Replacing the goniometer by this angle leaves the repetition count unchanged on 21 of 21 records; the measured range of motion is
  about 1 deg smaller (the filter rounds the peaks). `check_all.py` repeats this check.
- Start-up and faults: until 60 s of data are available only the offset is estimated (a few ms of error); the link-delay estimate
  needs 10 exchanges (20 s) and is slew-limited to 0.5 ms per update, so the time base does not step. A sample index that goes
  backwards (module restart, counter wrap) re-initialises the estimator; link stalls and duplicated packets are rejected.
  These cases are covered by `tests/test_imu.py`.

Limits of the model:
- IMU signals are synthesised from the goniometer with a planar model; link delays, loss, sensor noise and bias are assumptions.
  Soft-tissue artefact, sensor-to-segment misalignment and out-of-plane motion are not modelled.
- The sample index is assumed to be paced by the controller's crystal timer (tens of ppm). The drift estimate is limited to 200 ppm;
  the firmware must not let the IMU's own output-data-rate oscillator pace the index.
- The "free-running" row uses an ideal time stamp at connection, which favours it.
- The 0.15 s playout delay that lets late packets fit is applied to the end of each record, not simulated packet by packet.
- No firmware exists.

"""
RU = f"""## Синхронизация часов двух модулей
Модули не соединены проводом; у каждого свой тактовый генератор и своё соединение Bluetooth LE. Уход часов, задержка до
интервала соединения, повторные передачи и потери пакетов моделируются в `monitor/imu.py`.

| Где | Обработка |
|---|---|
| Модуль | наклон сегмента комплементарным фильтром (гироскоп + акселерометр, постоянная времени 0,5 с), оценка смещения нуля гироскопа в покое; передаётся одно значение наклона на отсчёт вместе с номером отсчёта |
| Планшет | сдвиг и уход часов каждого модуля по огибающей минимальных задержек прихода пакетов (окна 2 с; уход оценивается после 60 с данных); минимальная задержка канала двусторонним обменом «запрос-ответ» (как в NTP) каждые 2 с; угол колена = наклон бедра - наклон голени на общей шкале времени |

Проверка: угол гониометра из 21 записи разгибания сидя задаёт два модельных IMU: как в записи (бедро неподвижно, голень
движется) и с движением обоих сегментов (бедро на 60 % угла колена с запаздыванием 0,15 с). До каждой записи модули были
подключены 30 минут. Ошибка считается относительно опорного угла в тот момент времени, который метод присвоил отсчёту;
подбор сдвига по времени не применяется.

| Способ привязки ко времени | Джиттер, мс (СКО) | Рассогласование модулей, мс | СКО ошибки угла (RMSE), сидя, ° (медиана / худшая запись) | RMSE, оба сегмента движутся, ° | Пиковая ошибка, ° (медианная запись: сидя / оба) |
|---|---|---|---|---|---|
{table("ru")}

Первые три строки без оценки смещения нуля гироскопа. Джиттер взят по худшему из двух модулей; рассогласование и джиттер
отсчитаны от истинного времени отсчётов в модели.

Выводы:
- При свободном ходе часы расходятся на {on['skew_ms_median']:.0f} мс за 30 минут (заданный уход +35 и -30 ppm), что даёт несколько градусов ошибки
  угла при движении. Метка по времени прихода не имеет ухода, но несёт весь джиттер канала. Отображение номера отсчёта убирает
  и то и другое; оценки ухода: {sy['drift_ppm_est'][0]} и {sy['drift_ppm_est'][1]} ppm поправки ко времени планшета (истинные -35 и +30).
- Оценка смещения нуля в покое снижает среднюю ошибку угла с {m0['mean_deg_median']} до {m1['mean_deg_median']}° в упражнении сидя, где нога отдыхает между
  повторами. Когда оба сегмента движутся непрерывно, интервалов покоя мало и выигрыш мал ({b0['mean_deg_median']} → {b1['mean_deg_median']}°). Само смещение
  (0,6 °/с) задано допущением.
- Двусторонний обмен снижает рассогласование модулей с {m1['skew_ms_median']:.0f} до {sy['skew_ms_median']} мс, а абсолютную ошибку времени с {m1['time_error_ms'][0]} / {m1['time_error_ms'][1]} мс
  до {sy['time_error_ms'][0]} / {sy['time_error_ms'][1]} мс (бедро / голень). Остаток равен половине асимметрии задержек «вверх» и «вниз» (заданы 4 и 6 мс).
- Правильная привязка ко времени в этой модели не уменьшает ошибку угла (RMSE {b1['rmse_deg_median']} → {by['rmse_deg_median']}° при движении обоих сегментов).
  Причина: акселерометр измеряет ещё и тангенциальное ускорение модуля на плече 0,14 м от оси сустава, из-за чего выход
  комплементарного фильтра опережает истинный наклон; неисправленная задержка канала случайно компенсировала часть этого
  опережения. При отключённом плече та же поправка времени снижает СКО ошибки угла с {r0m['sd_deg_median']} до {r0s['sd_deg_median']}° (оба сегмента) и с
  {s0m['sd_deg_median']} до {s0s['sd_deg_median']}° (сидя). Значит, остаток это ошибка фильтра ориентации (лечится компенсацией плеча или большей постоянной
  времени), а не ошибка синхронизации. Измеренная задержка оставлена, потому что ЭМГ и движение должны лежать на истинной
  шкале времени.
- Пиковая ошибка по всем записям: {worst}°, на резкой смене направления (угловое ускорение выше 1600 °/с²).
- Замена гониометра этим углом не меняет счёт повторов на 21 записи из 21; измеренный объём движения меньше примерно на 1°
  (фильтр сглаживает пики). `check_all.py` повторяет эту проверку.
- Запуск и отказы: до накопления 60 с данных оценивается только сдвиг (ошибка несколько мс); оценка задержки канала требует
  10 обменов (20 с) и меняется не быстрее 0,5 мс за обновление, поэтому шкала времени не скачет. Номер отсчёта, пошедший
  назад (перезапуск модуля, переполнение счётчика), перезапускает оценку; зависания канала и повторные пакеты отбрасываются.
  Эти случаи покрыты тестами `tests/test_imu.py`.

Ограничения модели:
- Сигналы IMU синтезированы из гониометра плоской моделью; задержки канала, потери, шум и смещение датчиков заданы
  допущениями. Не моделируются: артефакт мягких тканей, перекос датчика относительно сегмента, движение вне сагиттальной плоскости.
- Принято, что номер отсчёта тактируется кварцевым таймером контроллера (десятки ppm). Оценка ухода ограничена 200 ppm;
  прошивка не должна тактировать счётчик собственным генератором частоты выдачи IMU.
- Строка «свободный ход» использует идеальную метку времени при подключении, что ей на руку.
- Задержка воспроизведения 0,15 с, позволяющая дождаться опоздавших пакетов, учтена на конце записи, а не моделируется попакетно.
- Прошивки нет.

"""
for name, text, a, b in (("README.md", EN, "## Clock synchronisation of the two modules", "## Detector result"), ("README.ru.md", RU, "## Синхронизация часов двух модулей", "## Результат детектора")):
    p = ROOT / name
    if not p.exists():
        continue
    s = p.read_text(); i, j = s.index(a), s.index(b)
    p.write_text(s[:i] + text + s[j:]); print("updated", name)

# Duty 0.1 · источники и воспроизводимость

Исходный комплект от 17 декабря 2026 года. Это исходники приложения, сценарии и тесты. Бинарные инструменты, пакеты Maven, образ Android и веса получаются отдельно. Проверку их доступности и совместимости нужно закончить в целевой среде. Версии ниже являются выбором проекта. Сверяй каждую загрузку с издателем.

## Движок и веса

- [LiteRT-LM для Android](https://developers.google.com/edge/litert-lm/android), [версия v0.19.1](https://github.com/google-ai-edge/LiteRT-LM/releases/tag/v0.19.1) и [исходные определения Kotlin](https://github.com/google-ai-edge/LiteRT-LM/tree/v0.19.1/kotlin/java/com/google/ai/edge/litertlm). Координаты проекта com.google.ai.edge.litertlm:litertlm-android:0.19.1. Перед запуском проверь реальный AAR, нативные библиотеки для нужной архитектуры и совпадение API. Настройки DutyBrain.kt используют CPU, без инструментов и автоматического вызова функций.
- [Карточка модели](https://huggingface.co/litert-community/gemma-4-E2B-it-litert-lm), [конкретная ревизия](https://huggingface.co/litert-community/gemma-4-E2B-it-litert-lm/commit/ee5aff3ceb300961612fa38b314dd4ff8dfabea0), [метаданные файла этой ревизии](https://huggingface.co/litert-community/gemma-4-E2B-it-litert-lm/blob/ee5aff3ceb300961612fa38b314dd4ff8dfabea0/gemma-4-E2B-it.litertlm).
- Параметры сверки в scripts/fetch_model.py, scripts/deploy.py и ModelFile.java заданы по опубликованным метаданным. Объём в десятичных гигабайтах равен 2 481 831 936 / 1 000 000 000 ≈ 2,48. До загрузки фактические байты на конкретном ПК не проверены.

~~~text
file      gemma-4-E2B-it.litertlm
revision  ee5aff3ceb300961612fa38b314dd4ff8dfabea0
bytes     2481831936
sha256    3bbd6af6e175fec302cf1a0ebbbf13a0dd15a446215e20abec980042d9f27415
~~~

## Инструменты Windows

| Компонент | Выбор и первичный источник для проверки |
| --- | --- |
| JDK | Доверенный 17 или 21 x64. Резервный [Temurin 17.0.21.1+2](https://github.com/adoptium/temurin17-binaries/releases/tag/jdk-17.0.21.1%2B2). Сценарий дополнительно запрашивает файл контрольной суммы издателя. |
| Gradle | Бинарный дистрибутив 8.13, [контрольные суммы](https://gradle.org/release-checksums/), [проверка зависимостей](https://docs.gradle.org/8.13/userguide/dependency_verification.html). |
| Android Gradle Plugin | 8.13.2, [выпуск и совместимость](https://developer.android.com/build/releases/agp-8-13-0-release-notes). |
| Kotlin | 2.3.21, [плагин Gradle](https://plugins.gradle.org/plugin/org.jetbrains.kotlin.android/2.3.21). |
| Android SDK | [Command-line tools и условия Google](https://developer.android.com/studio#command-tools), [sdkmanager](https://developer.android.com/tools/sdkmanager), [avdmanager](https://developer.android.com/tools/avdmanager). Проверить архив Windows 15859902. Платформа 35, Build Tools 35.0.0, platform-tools. |
| Python | Существующий 3.10+ либо [CPython 3.14.11 embeddable x64](https://www.python.org/downloads/release/python-31411/). В скриптах достаточно стандартной библиотеки. |
| Проверка результата | [apksigner](https://developer.android.com/tools/apksigner), [Android Debug Bridge](https://developer.android.com/tools/adb), [Android Emulator](https://developer.android.com/studio/run/emulator-commandline). |

Точные имена архивов и эталонные SHA-256 хранятся в scripts/setup-windows.ps1 и scripts/python-windows.ps1. При расхождении не запускай содержимое. Сначала проверь публикацию и доступные официальные версии. Сохрани информацию об изменениях и первичные ссылки. Для пакетов без точной ревизии в sdkmanager зафиксируй установленные версии из source.properties. Проверки в комплекте не подтверждают безопасность всех сторонних зависимостей. До внешнего распространения отдельно проверь лицензии, уведомления и подпись.

## Границы прототипа

- Экран написан на Android Views. Интерфейс к движку прямой. Серверы сторонних агентов, их файлы инструкций и системные промпты в проект не добавлялись.
- База ChatStore хранит завершённые сообщения и отметки о прерывании. Интерфейс выводит до 40 последних пар. В контекст передаются до 6 недавних завершённых пар в пределах 900 единиц UTF-16. Лимит запроса равен 1800 единицам, конфигурация движка запрашивает 4096 токенов и ограничивает ответ 512 токенами. При исключении инициализации JNI повторная попытка на CPU использует один поток, 2048 токенов и отключённый кеш. Это начальные параметры исходников, подлежащие проверке.
- Даже исправный тест с кодами не подтверждает качество всех ответов. Проверь два сообщения на русском и связь между ними. Независимо от движка приложение не должно обещать реальные действия за пределами чата.

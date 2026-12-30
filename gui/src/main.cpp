// SPDX-License-Identifier: GPL-3.0-or-later
#include "backend.h"

#include <QColor>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QImage>
#include <QJsonDocument>
#include <QPalette>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickStyle>
#include <QQuickWindow>
#include <QTimer>

#include <cstdio>

namespace {

void applyTestDarkPalette()
{
    QPalette dark;
    dark.setColor(QPalette::Window, QColor(0x20, 0x23, 0x26));
    dark.setColor(QPalette::WindowText, QColor(0xf0, 0xf2, 0xf5));
    dark.setColor(QPalette::Base, QColor(0x1b, 0x1e, 0x20));
    dark.setColor(QPalette::AlternateBase, QColor(0x28, 0x2c, 0x31));
    dark.setColor(QPalette::Text, QColor(0xf0, 0xf2, 0xf5));
    dark.setColor(QPalette::Button, QColor(0x2d, 0x32, 0x38));
    dark.setColor(QPalette::ButtonText, QColor(0xf0, 0xf2, 0xf5));
    dark.setColor(QPalette::Highlight, QColor(0x3d, 0xae, 0xe9));
    dark.setColor(QPalette::HighlightedText, QColor(0xff, 0xff, 0xff));
    dark.setColor(QPalette::PlaceholderText, QColor(0x9a, 0xa1, 0xa9));
    dark.setColor(QPalette::ToolTipBase, QColor(0x2a, 0x2e, 0x32));
    dark.setColor(QPalette::ToolTipText, QColor(0xf0, 0xf2, 0xf5));
    QGuiApplication::setPalette(dark);
}

QString argValue(const QStringList &args, const QString &flag)
{
    const int idx = args.indexOf(flag);
    if (idx >= 0 && idx + 1 < args.size())
        return args.at(idx + 1);
    return QString();
}

} // namespace

int main(int argc, char **argv)
{
    QGuiApplication app(argc, argv);
    QCoreApplication::setApplicationName(QStringLiteral("xefg-rdna2-gui"));
    QCoreApplication::setApplicationVersion(QStringLiteral("1.0.0"));
    QCoreApplication::setOrganizationName(QStringLiteral("xefg-rdna2-linux"));
    QQuickStyle::setFallbackStyle(QStringLiteral("Fusion"));

    const QStringList args = app.arguments();
    if (argValue(args, QStringLiteral("--force-theme")) == QStringLiteral("dark"))
        applyTestDarkPalette();

    Backend backend;
    QQmlApplicationEngine engine;
    QObject::connect(&engine, &QQmlApplicationEngine::objectCreationFailed, &app,
                     []() { std::fprintf(stderr, "QML object creation failed\n"); });
    engine.rootContext()->setContextProperty(QStringLiteral("backend"), &backend);
    engine.load(QUrl(QStringLiteral("qrc:/Main.qml")));
    if (engine.rootObjects().isEmpty()) {
        std::fprintf(stderr, "QML root objects empty\n");
        return 1;
    }

    int frameCount = 0;
    auto *rootWin = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
    if (rootWin) {
        QObject::connect(rootWin, &QQuickWindow::frameSwapped, &app, [&]() { ++frameCount; });
        const QString sizeSpec = argValue(args, QStringLiteral("--capture-size"));
        if (!sizeSpec.isEmpty()) {
            const QStringList parts = sizeSpec.split(QLatin1Char('x'));
            if (parts.size() == 2) {
                bool okW = false, okH = false;
                const int w = parts.at(0).toInt(&okW);
                const int h = parts.at(1).toInt(&okH);
                if (okW && okH && w >= 400 && h >= 400)
                    rootWin->resize(w, h);
            }
        }
        if (args.contains(QStringLiteral("--expand-advanced"))) {
            rootWin->setProperty("advancedExpanded", true);
            QTimer::singleShot(0, &backend, [&backend]() { backend.ensureAdvancedLoaded(); });
        }
        if (argValue(args, QStringLiteral("--force-theme")) == QStringLiteral("dark"))
            rootWin->setProperty("darkThemeOverride", true);
    }

    const QString capturePath = argValue(args, QStringLiteral("--capture-window"));
    if (!capturePath.isEmpty()) {
        const int delayMs = argValue(args, QStringLiteral("--capture-delay-ms")).toInt();
        const QString selectFolder = argValue(args, QStringLiteral("--select-folder"));
        const int selectIdx = args.contains(QStringLiteral("--select-game-index"))
            ? argValue(args, QStringLiteral("--select-game-index")).toInt() : -1;
        const bool openConfirm = args.contains(QStringLiteral("--open-confirm"));

        bool selectionTriggered = false;
        bool confirmTriggered = false;
        bool captureScheduled = false;
        auto *poll = new QTimer(&app);
        QObject::connect(poll, &QTimer::timeout, &app, [&, poll, delayMs, selectFolder, selectIdx, openConfirm, capturePath]() {
            if (captureScheduled)
                return;
            if (!rootWin || !rootWin->isVisible() || frameCount < 2)
                return;
            if (backend.busy())
                return;
            if (!selectionTriggered) {
                if (!selectFolder.isEmpty()) {
                    selectionTriggered = true;
                    backend.selectManualFolder(selectFolder);
                    return;
                }
                if (selectIdx >= 0 && selectIdx < backend.games().size()) {
                    selectionTriggered = true;
                    backend.selectGameByIndex(selectIdx);
                    return;
                }
                selectionTriggered = true;
            }
            if (openConfirm && !confirmTriggered) {
                confirmTriggered = true;
                backend.prepareInstall();
                return;
            }
            if (openConfirm && !backend.pendingConfirm().value(QStringLiteral("active")).toBool())
                return;
            if (openConfirm) {
                QMetaObject::invokeMethod(rootWin, "ensureConfirmOpen");
            }
            captureScheduled = true;
            poll->stop();
            QTimer::singleShot(qMax(120, delayMs), &app, [rootWin, capturePath]() {
                const QImage img = rootWin->grabWindow();
                if (img.isNull() || img.width() <= 0 || img.height() <= 0) {
                    std::fprintf(stderr, "CAPTURE_FAIL empty_image platform=%s\n",
                                 QGuiApplication::platformName().toUtf8().constData());
                    QCoreApplication::exit(5);
                    return;
                }
                QDir().mkpath(QFileInfo(capturePath).absolutePath());
                if (!img.save(capturePath, "PNG")) {
                    std::fprintf(stderr, "CAPTURE_FAIL save_error path=%s\n",
                                 capturePath.toUtf8().constData());
                    QCoreApplication::exit(6);
                    return;
                }
                std::fprintf(stdout, "CAPTURE_OK path=%s size=%dx%d visible=%d exposed=%d platform=%s\n",
                             capturePath.toUtf8().constData(),
                             img.width(), img.height(),
                             rootWin->isVisible() ? 1 : 0,
                             rootWin->isExposed() ? 1 : 0,
                             QGuiApplication::platformName().toUtf8().constData());
                std::fflush(stdout);
                QCoreApplication::quit();
            });
        });
        poll->start(80);
        QTimer::singleShot(25000, &app, []() {
            std::fprintf(stderr, "CAPTURE_FAIL timeout\n");
            QCoreApplication::exit(2);
        });
        return app.exec();
    }

    if (args.contains(QStringLiteral("--smoke-test"))) {
        bool advancedRequested = false;
        auto *poll = new QTimer(&app);
        QObject::connect(poll, &QTimer::timeout, &app, [&, poll]() {
            if (backend.busy())
                return;
            if (!advancedRequested && (backend.doctor().isEmpty() || backend.profiles().isEmpty())) {
                advancedRequested = true;
                backend.ensureAdvancedLoaded();
                return;
            }
            if (backend.doctor().isEmpty() || backend.profiles().isEmpty())
                return;
            poll->stop();
            const bool isVisible = rootWin && rootWin->isVisible();
            const bool isExposed = rootWin && rootWin->isExposed();
            if (!isVisible) {
                std::fprintf(stderr, "GUI_SMOKE_FAIL root_window_not_visible root=%d platform=%s\n",
                             rootWin ? 1 : 0,
                             QGuiApplication::platformName().toUtf8().constData());
                QCoreApplication::exit(4);
                return;
            }
            const QString report = QDir::tempPath()
                + QStringLiteral("/xefg-gui-smoke-%1.json").arg(QCoreApplication::applicationPid());
            backend.exportReport(report);
            QFile file(report);
            bool exportOk = false;
            if (file.open(QIODevice::ReadOnly)) {
                const QByteArray bytes = file.readAll();
                const QJsonDocument doc = QJsonDocument::fromJson(bytes);
                exportOk = doc.isObject() && !bytes.contains(QDir::homePath().toUtf8());
                file.close();
            }
            QFile::remove(report);
            if (!exportOk) {
                std::fprintf(stderr, "GUI_SMOKE_FAIL export\n");
                QCoreApplication::exit(3);
                return;
            }
            std::fprintf(stdout,
                         "GUI_SMOKE_OK doctor=%d profiles=%d games=%d export=%d visible=%d exposed=%d frames=%d platform=%s\n",
                         backend.doctor().isEmpty() ? 0 : 1,
                         backend.profiles().isEmpty() ? 0 : 1,
                         static_cast<int>(backend.games().size()),
                         exportOk ? 1 : 0,
                         isVisible ? 1 : 0,
                         isExposed ? 1 : 0,
                         frameCount,
                         QGuiApplication::platformName().toUtf8().constData());
            std::fflush(stdout);
            QCoreApplication::quit();
        });
        poll->start(100);
        QTimer::singleShot(15000, &app, []() {
            std::fprintf(stderr, "GUI_SMOKE_FAIL timeout\n");
            QCoreApplication::exit(2);
        });
    }
    return app.exec();
}

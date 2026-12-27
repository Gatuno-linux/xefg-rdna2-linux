// SPDX-License-Identifier: GPL-3.0-or-later
#include "backend.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickStyle>
#include <QTimer>

#include <cstdio>

int main(int argc, char **argv)
{
    QGuiApplication app(argc, argv);
    QCoreApplication::setApplicationName(QStringLiteral("xefg-rdna2-gui"));
    QCoreApplication::setOrganizationName(QStringLiteral("xefg-rdna2-linux"));
    QQuickStyle::setFallbackStyle(QStringLiteral("Fusion"));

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

    const QStringList args = app.arguments();
    if (args.contains(QStringLiteral("--smoke-test"))) {
        auto *poll = new QTimer(&app);
        QObject::connect(poll, &QTimer::timeout, &app, [&]() {
            if (backend.busy() || backend.doctor().isEmpty() || backend.profiles().isEmpty())
                return;
            poll->stop();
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
            std::fprintf(stdout, "GUI_SMOKE_OK doctor=%d profiles=%d games=%d export=%d\n",
                         backend.doctor().isEmpty() ? 0 : 1,
                         backend.profiles().isEmpty() ? 0 : 1,
                         static_cast<int>(backend.games().size()),
                         exportOk ? 1 : 0);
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

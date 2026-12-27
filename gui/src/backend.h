// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QObject>
#include <QProcess>
#include <QString>
#include <QStringList>
#include <QVariantList>
#include <QVariantMap>

class Backend final : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString repoRoot READ repoRoot CONSTANT)
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    Q_PROPERTY(QVariantMap doctor READ doctor NOTIFY doctorChanged)
    Q_PROPERTY(QVariantMap status READ status NOTIFY statusChanged)
    Q_PROPERTY(QVariantMap profiles READ profiles NOTIFY profilesChanged)
    Q_PROPERTY(QVariantList games READ games NOTIFY gamesChanged)
    Q_PROPERTY(QString log READ log NOTIFY logChanged)
    Q_PROPERTY(QString selectedRoot READ selectedRoot WRITE setSelectedRoot NOTIFY selectedRootChanged)
    Q_PROPERTY(QString lastMessage READ lastMessage NOTIFY messageChanged)
    Q_PROPERTY(QString lastError READ lastError NOTIFY messageChanged)

public:
    explicit Backend(QObject *parent = nullptr);

    QString repoRoot() const;
    bool busy() const { return m_busy; }
    QVariantMap doctor() const { return m_doctor; }
    QVariantMap status() const { return m_status; }
    QVariantMap profiles() const { return m_profiles; }
    QVariantList games() const { return m_games; }
    QString log() const { return m_log; }
    QString selectedRoot() const { return m_selectedRoot; }
    QString lastMessage() const { return m_lastMessage; }
    QString lastError() const { return m_lastError; }
    void setSelectedRoot(const QString &root);

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void refreshStatus();
    Q_INVOKABLE void loadProfiles();
    Q_INVOKABLE void loadGames();
    Q_INVOKABLE void verifyInstall();
    Q_INVOKABLE void exportReport(const QString &path);
    Q_INVOKABLE void runAction(const QString &action,
                               const QString &payloadDir,
                               const QString &payloadArchive,
                               const QString &depsDir,
                               const QString &mfgUnlocker,
                               bool dryRun,
                               bool adoptExisting,
                               bool offline);

signals:
    void busyChanged();
    void doctorChanged();
    void statusChanged();
    void profilesChanged();
    void gamesChanged();
    void logChanged();
    void selectedRootChanged();
    void messageChanged();
    void actionFinished(bool ok, const QString &message);

private slots:
    void onProcessFinished(int exitCode, QProcess::ExitStatus exitStatus);
    void onProcessError(QProcess::ProcessError error);

private:
    enum class Kind { None, Doctor, Status, Verify, Profiles, Games, Action };
    enum class Chain { None, Status, Profiles };

    void start(const QStringList &args, Kind kind, Chain chain = Chain::None);
    void handleJson(const QByteArray &data, bool allowNonZero);
    QString sanitize(QString text) const;
    void appendLog(const QString &line);
    void setBusy(bool value);
    void setMessage(const QString &message, const QString &error = {});
    void finishAction(bool ok, const QString &message);

    QProcess m_process;
    Kind m_kind = Kind::None;
    Chain m_chain = Chain::None;
    QString m_actionName;
    bool m_actionDryRun = false;
    bool m_busy = false;
    QVariantMap m_doctor;
    QVariantMap m_status;
    QVariantMap m_profiles;
    QVariantList m_games;
    QString m_log;
    QString m_selectedRoot;
    QString m_lastMessage;
    QString m_lastError;
    QString m_root;
};

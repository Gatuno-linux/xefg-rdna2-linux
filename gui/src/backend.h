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
    Q_PROPERTY(bool mutating READ mutating NOTIFY busyChanged)
    Q_PROPERTY(QString busyStage READ busyStage NOTIFY busyChanged)
    Q_PROPERTY(bool canSelect READ canSelect NOTIFY busyChanged)
    Q_PROPERTY(QVariantMap doctor READ doctor NOTIFY doctorChanged)
    Q_PROPERTY(QVariantMap status READ status NOTIFY statusChanged)
    Q_PROPERTY(QVariantMap profiles READ profiles NOTIFY profilesChanged)
    Q_PROPERTY(QVariantList games READ games NOTIFY gamesChanged)
    Q_PROPERTY(int selectedGameIndex READ selectedGameIndex NOTIFY selectionChanged)
    Q_PROPERTY(QString selectedGameId READ selectedGameId NOTIFY selectionChanged)
    Q_PROPERTY(QString selectedGameName READ selectedGameName NOTIFY selectionChanged)
    Q_PROPERTY(QString effectiveTarget READ effectiveTarget NOTIFY inspectionChanged)
    Q_PROPERTY(QVariantMap targetInspection READ targetInspection NOTIFY inspectionChanged)
    Q_PROPERTY(QVariantMap kitInfo READ kitInfo NOTIFY inspectionChanged)
    Q_PROPERTY(QVariantMap pendingConfirm READ pendingConfirm NOTIFY pendingConfirmChanged)
    Q_PROPERTY(QString log READ log NOTIFY logChanged)
    Q_PROPERTY(QString selectedRoot READ selectedRoot WRITE setSelectedRoot NOTIFY selectedRootChanged)
    Q_PROPERTY(QString lastMessage READ lastMessage NOTIFY messageChanged)
    Q_PROPERTY(QString lastError READ lastError NOTIFY messageChanged)
    Q_PROPERTY(bool lastVerifyPassed READ lastVerifyPassed NOTIFY inspectionChanged)
    Q_PROPERTY(quint64 selectionGeneration READ selectionGeneration NOTIFY selectionChanged)

public:
    explicit Backend(QObject *parent = nullptr);
    ~Backend() override;

    QString repoRoot() const;
    bool busy() const { return m_busy; }
    bool mutating() const { return m_busy && m_kind == Kind::Action; }
    QString busyStage() const { return m_busyStage; }
    bool canSelect() const { return !m_busy; }
    QVariantMap doctor() const { return m_doctor; }
    QVariantMap status() const { return m_status; }
    QVariantMap profiles() const { return m_profiles; }
    QVariantList games() const { return m_games; }
    int selectedGameIndex() const { return m_selectedGameIndex; }
    QString selectedGameId() const { return m_selectedGameId; }
    QString selectedGameName() const { return m_selectedGameName; }
    QString effectiveTarget() const { return m_effectiveTarget; }
    QVariantMap targetInspection() const { return m_targetInspection; }
    QVariantMap kitInfo() const { return m_kitInfo; }
    QVariantMap pendingConfirm() const { return m_pendingConfirm; }
    QString log() const { return m_log; }
    QString selectedRoot() const { return m_selectedRoot; }
    QString lastMessage() const { return m_lastMessage; }
    QString lastError() const { return m_lastError; }
    bool lastVerifyPassed() const { return m_lastVerifyPassed; }
    quint64 selectionGeneration() const { return m_selectionGeneration; }
    void setSelectedRoot(const QString &root);

    Q_INVOKABLE void bootstrap();
    Q_INVOKABLE void ensureAdvancedLoaded();
    Q_INVOKABLE void refresh();
    Q_INVOKABLE void refreshStatus();
    Q_INVOKABLE void loadProfiles();
    Q_INVOKABLE void loadGames();
    Q_INVOKABLE void verifyInstall();
    Q_INVOKABLE void exportReport(const QString &path);
    Q_INVOKABLE void copyToClipboard(const QString &text);

    Q_INVOKABLE void selectGameByIndex(int index);
    Q_INVOKABLE void selectManualFolder(const QString &path);
    Q_INVOKABLE void selectAmbiguousTarget(const QString &candidatePath);
    Q_INVOKABLE void reinspectCurrent();

    Q_INVOKABLE void prepareOnline(bool withHost);
    Q_INVOKABLE void prepareInstall();
    Q_INVOKABLE void prepareManualInstall(const QString &payloadDir,
                                          const QString &payloadArchive,
                                          const QString &depsDir,
                                          const QString &mfgUnlocker,
                                          bool adoptExisting,
                                          bool offline);
    Q_INVOKABLE void prepareRepair();
    Q_INVOKABLE void prepareUpdate();
    Q_INVOKABLE void prepareRollback();
    Q_INVOKABLE void prepareUninstall();
    Q_INVOKABLE void confirmAndExecute();
    Q_INVOKABLE void cancelConfirmation();

    Q_INVOKABLE void runAction(const QString &action,
                               const QString &payloadDir,
                               const QString &payloadArchive,
                               const QString &depsDir,
                               const QString &mfgUnlocker,
                               bool dryRun,
                               bool adoptExisting,
                               bool offline);

    // Helper exposed for automated verification tests (reads internal raw target).
    QString effectiveTargetRaw() const { return m_effectiveTargetRaw; }

signals:
    void busyChanged();
    void doctorChanged();
    void statusChanged();
    void profilesChanged();
    void gamesChanged();
    void selectionChanged();
    void inspectionChanged();
    void pendingConfirmChanged();
    void confirmReady();
    void logChanged();
    void selectedRootChanged();
    void messageChanged();
    void actionFinished(bool ok, const QString &message);

private slots:
    void onProcessFinished(int exitCode, QProcess::ExitStatus exitStatus);
    void onProcessError(QProcess::ProcessError error);

private:
    enum class Kind { None, Doctor, Status, Verify, Profiles, Games, Inspect, PrepareAction, Action };
    enum class Chain { None, Status, Profiles, GamesThenDoctor, VerifyThenInspect, InspectAfterAction };

    void start(const QStringList &args, Kind kind, const QString &stage,
               quint64 generation, Chain chain = Chain::None, bool preserveMessage = false);
    void startInspect(const QString &rawDir, const QString &stage = QStringLiteral("Verificando OptiScaler…"),
                      bool preserveMessage = false);
    void prepareActionInternal(const QString &action,
                               const QString &payloadDir = {},
                               const QString &payloadArchive = {},
                               const QString &depsDir = {},
                               const QString &mfgUnlocker = {},
                               bool adoptExisting = false,
                               bool offline = true,
                               bool repair = false);
    void invalidateTargetState();
    QString expandDisplayPath(const QString &path) const;
    QString sanitize(QString text) const;
    QVariantMap sanitizeInspectionForUi(const QVariantMap &rawMap);
    void handleJson(const QByteArray &data, quint64 jobGen);
    void appendLog(const QString &line);
    void setBusy(bool value, const QString &stage = {});
    void setMessage(const QString &message, const QString &error = {});
    QString currentActionTargetRaw() const;
    QString resolveRawCandidate(const QString &displayOrRaw) const;
    void queuePendingAction(const QString &action,
                            const QString &targetRaw,
                            const QString &targetDisplay,
                            const QString &payloadDir,
                            const QString &payloadArchive,
                            const QString &depsDir,
                            const QString &mfgUnlocker,
                            bool adoptExisting,
                            bool offline,
                            bool repair,
                            const QStringList &summaryLines,
                            quint64 generation);

    QProcess m_process;
    Kind m_kind = Kind::None;
    Chain m_chain = Chain::None;
    bool m_bootstrapMode = false;
    bool m_advancedLoading = false;
    bool m_bootstrapDoctorDone = false;
    bool m_bootstrapProfilesDone = false;
    quint64 m_selectionGeneration = 0;
    quint64 m_activeGeneration = 0;

    QString m_actionName;
    bool m_actionDryRun = false;
    QString m_actionTargetRaw;
    QString m_actionStateFingerprint;
    QString m_actionPayloadDir;
    QString m_actionPayloadArchive;
    QString m_actionDepsDir;
    QString m_actionMfgUnlocker;
    bool m_actionAdopt = false;
    bool m_actionOffline = true;
    bool m_actionRepair = false;
    QString m_pendingSuccessMsg;

    bool m_busy = false;
    QString m_busyStage;

    QVariantMap m_doctor;
    QVariantMap m_status;
    QVariantMap m_profiles;
    QVariantList m_games;

    int m_selectedGameIndex = -1;
    QString m_selectedGameId;
    QString m_selectedGameName;
    QString m_selectedInputRaw;
    QString m_effectiveTarget;
    QString m_effectiveTargetRaw;
    QString m_stateFingerprint;
    QStringList m_candidatesRaw;
    QStringList m_candidatesDisplay;
    QVariantMap m_targetInspection;
    QVariantMap m_kitInfo;
    QString m_kitPayloadDirRaw;
    QString m_kitDepsDirRaw;
    QVariantMap m_pendingConfirm;
    bool m_lastVerifyPassed = false;

    QString m_log;
    QString m_selectedRoot;
    QString m_lastMessage;
    QString m_lastError;
    QString m_root;
};

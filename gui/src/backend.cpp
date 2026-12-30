// SPDX-License-Identifier: GPL-3.0-or-later
#include "backend.h"

#include <QClipboard>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcessEnvironment>
#include <QSaveFile>
#include <QStandardPaths>

Backend::Backend(QObject *parent)
    : QObject(parent)
{
    QString root = qEnvironmentVariable("XEFG_REPO_ROOT");
    if (root.isEmpty()) {
#ifdef XEFG_SOURCE_ROOT
        const QString compiled = QStringLiteral(XEFG_SOURCE_ROOT);
        if (QFileInfo::exists(compiled + QStringLiteral("/tools/install.py")))
            root = compiled;
#endif
    }
    if (root.isEmpty()) {
        const QString cwd = QDir::currentPath();
        if (QFileInfo::exists(cwd + QStringLiteral("/tools/install.py")))
            root = cwd;
    }
    m_root = QDir(root).absolutePath();

    connect(&m_process, &QProcess::finished, this, &Backend::onProcessFinished);
    connect(&m_process, &QProcess::errorOccurred, this, &Backend::onProcessError);
}

Backend::~Backend()
{
    if (m_process.state() != QProcess::NotRunning) {
        if (m_kind == Kind::Action) {
            // Give an active transactional write a short chance to commit cleanly.
            m_process.waitForFinished(5000);
        }
        if (m_process.state() != QProcess::NotRunning) {
            m_process.terminate();
            if (!m_process.waitForFinished(1500)) {
                m_process.kill();
                m_process.waitForFinished(1000);
            }
        }
    }
}

QString Backend::repoRoot() const
{
    return m_root;
}

QString Backend::expandDisplayPath(const QString &path) const
{
    const QString trimmed = path.trimmed();
    if (trimmed == QStringLiteral("~"))
        return QDir::homePath();
    if (trimmed.startsWith(QStringLiteral("~/")))
        return QDir::homePath() + trimmed.mid(1);
    return trimmed;
}

QString Backend::sanitize(QString text) const
{
    const QString home = QDir::homePath();
    if (!home.isEmpty() && home != QStringLiteral("/"))
        text.replace(home, QStringLiteral("~"));
    return text;
}

void Backend::setSelectedRoot(const QString &root)
{
    const QString trimmed = root.trimmed();
    if (trimmed == m_selectedRoot)
        return;
    m_selectedRoot = trimmed;
    emit selectedRootChanged();
}

void Backend::setBusy(bool value, const QString &stage)
{
    const QString nextStage = value ? stage : QString();
    if (m_busy == value && m_busyStage == nextStage)
        return;
    m_busy = value;
    m_busyStage = nextStage;
    emit busyChanged();
}

void Backend::setMessage(const QString &message, const QString &error)
{
    m_lastMessage = sanitize(message);
    m_lastError = sanitize(error);
    emit messageChanged();
}

void Backend::appendLog(const QString &line)
{
    if (line.isEmpty())
        return;
    m_log += line;
    if (!m_log.endsWith(QLatin1Char('\n')))
        m_log += QLatin1Char('\n');
    if (m_log.size() > 160000)
        m_log = m_log.right(150000);
    emit logChanged();
}

void Backend::invalidateTargetState()
{
    ++m_selectionGeneration;
    m_effectiveTarget.clear();
    m_effectiveTargetRaw.clear();
    m_stateFingerprint.clear();
    m_pendingSuccessMsg.clear();
    m_candidatesRaw.clear();
    m_candidatesDisplay.clear();
    m_targetInspection.clear();
    m_status.clear();
    m_lastVerifyPassed = false;
    if (!m_pendingConfirm.isEmpty()) {
        m_pendingConfirm.clear();
        emit pendingConfirmChanged();
    }
    setSelectedRoot(QString());
    emit statusChanged();
    emit inspectionChanged();
    emit selectionChanged();
}

void Backend::start(const QStringList &args, Kind kind, const QString &stage,
                    quint64 generation, Chain chain, bool preserveMessage)
{
    if (m_busy) {
        setMessage(QString(), QStringLiteral("Outra operação já está em andamento."));
        return;
    }
    const QString python = QStandardPaths::findExecutable(QStringLiteral("python3"));
    const QString script = m_root + QStringLiteral("/tools/install.py");
    if (python.isEmpty() || !QFileInfo::exists(script)) {
        setMessage(QString(), QStringLiteral("python3 ou tools/install.py não encontrado."));
        return;
    }
    m_kind = kind;
    m_chain = chain;
    m_activeGeneration = generation;
    setBusy(true, stage);
    if (!preserveMessage && kind != Kind::Doctor && kind != Kind::Profiles)
        setMessage(QString(), QString());

    QStringList fullArgs;
    fullArgs << QStringLiteral("-B") << script << args;
    appendLog(sanitize(QStringLiteral("$ python3 -B tools/install.py ") + args.join(QLatin1Char(' '))));

    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.insert(QStringLiteral("PYTHONDONTWRITEBYTECODE"), QStringLiteral("1"));
    m_process.setProcessEnvironment(env);
    m_process.setWorkingDirectory(m_root);
    m_process.setProgram(python);
    m_process.setArguments(fullArgs);
    m_process.start();
}

void Backend::startInspect(const QString &rawDir, const QString &stage, bool preserveMessage)
{
    if (rawDir.isEmpty())
        return;
    QStringList args;
    args << QStringLiteral("--inspect-target") << rawDir << QStringLiteral("--json");
    start(args, Kind::Inspect, stage, m_selectionGeneration, Chain::None, preserveMessage);
}

void Backend::bootstrap()
{
    if (m_busy)
        return;
    // Fast startup: only scan games (+ inspect if 1 game). Doctor/profiles load lazily when Advanced opens.
    m_bootstrapMode = true;
    QStringList args;
    args << QStringLiteral("--list-games") << QStringLiteral("--json");
    start(args, Kind::Games, QStringLiteral("Buscando jogos…"), m_selectionGeneration);
}

void Backend::ensureAdvancedLoaded()
{
    if (m_busy)
        return;
    if (m_doctor.isEmpty()) {
        m_advancedLoading = true;
        QStringList args;
        args << QStringLiteral("--doctor") << QStringLiteral("--json");
        start(args, Kind::Doctor, QStringLiteral("Carregando diagnóstico…"), m_selectionGeneration, Chain::None, true);
        return;
    }
    if (m_profiles.isEmpty()) {
        m_advancedLoading = false;
        QStringList args;
        args << QStringLiteral("--list-profiles") << QStringLiteral("--json");
        start(args, Kind::Profiles, QStringLiteral("Carregando perfis…"), m_selectionGeneration, Chain::None, true);
    }
}

void Backend::refresh()
{
    QStringList args;
    args << QStringLiteral("--doctor") << QStringLiteral("--json");
    start(args, Kind::Doctor, QStringLiteral("Atualizando diagnóstico…"), m_selectionGeneration, Chain::Status);
}

void Backend::refreshStatus()
{
    const QString target = currentActionTargetRaw();
    if (target.isEmpty()) {
        setMessage(QString(), QStringLiteral("Selecione um jogo ou pasta com OptiScaler primeiro."));
        return;
    }
    QStringList args;
    args << QStringLiteral("--status") << QStringLiteral("--json")
         << QStringLiteral("--optiscaler-dir") << target;
    start(args, Kind::Status, QStringLiteral("Consultando status…"), m_selectionGeneration);
}

void Backend::loadProfiles()
{
    QStringList args;
    args << QStringLiteral("--list-profiles") << QStringLiteral("--json");
    start(args, Kind::Profiles, QStringLiteral("Carregando perfis…"), m_selectionGeneration);
}

void Backend::loadGames()
{
    if (m_busy)
        return;
    QStringList args;
    args << QStringLiteral("--list-games") << QStringLiteral("--json");
    start(args, Kind::Games, QStringLiteral("Buscando jogos…"), m_selectionGeneration);
}

void Backend::selectGameByIndex(int index)
{
    if (m_busy) {
        setMessage(QString(), QStringLiteral("Aguarde a operação atual terminar antes de trocar de jogo."));
        return;
    }
    if (index < 0 || index >= m_games.size()) {
        m_selectedGameIndex = -1;
        m_selectedGameId.clear();
        m_selectedGameName.clear();
        m_selectedInputRaw.clear();
        invalidateTargetState();
        return;
    }
    const QVariantMap game = m_games.at(index).toMap();
    m_selectedGameIndex = index;
    m_selectedGameId = game.value(QStringLiteral("game_id")).toString();
    m_selectedGameName = game.value(QStringLiteral("name")).toString();
    m_selectedInputRaw = expandDisplayPath(game.value(QStringLiteral("game_dir")).toString());
    invalidateTargetState();
    startInspect(m_selectedInputRaw, QStringLiteral("Verificando OptiScaler…"));
}

void Backend::selectManualFolder(const QString &path)
{
    if (m_busy) {
        setMessage(QString(), QStringLiteral("Aguarde a operação atual terminar antes de trocar de pasta."));
        return;
    }
    const QString raw = expandDisplayPath(path);
    if (raw.isEmpty())
        return;
    m_selectedGameIndex = -1;
    m_selectedGameId.clear();
    m_selectedGameName = QFileInfo(raw).fileName();
    if (m_selectedGameName.isEmpty())
        m_selectedGameName = sanitize(raw);
    m_selectedInputRaw = raw;
    invalidateTargetState();
    startInspect(m_selectedInputRaw, QStringLiteral("Analisando pasta selecionada…"));
}

QString Backend::resolveRawCandidate(const QString &displayOrRaw) const
{
    for (int i = 0; i < m_candidatesDisplay.size() && i < m_candidatesRaw.size(); ++i) {
        if (m_candidatesDisplay.at(i) == displayOrRaw || m_candidatesRaw.at(i) == displayOrRaw)
            return m_candidatesRaw.at(i);
    }
    return expandDisplayPath(displayOrRaw);
}

void Backend::selectAmbiguousTarget(const QString &candidatePath)
{
    if (m_busy)
        return;
    const QString raw = resolveRawCandidate(candidatePath);
    if (raw.isEmpty())
        return;
    m_selectedInputRaw = raw;
    invalidateTargetState();
    startInspect(raw, QStringLiteral("Verificando pasta escolhida…"));
}

void Backend::reinspectCurrent()
{
    if (m_busy)
        return;
    if (!m_selectedInputRaw.isEmpty()) {
        startInspect(m_selectedInputRaw, QStringLiteral("Atualizando estado…"));
    } else if (!m_selectedRoot.trimmed().isEmpty()) {
        startInspect(expandDisplayPath(m_selectedRoot), QStringLiteral("Atualizando estado…"));
    }
}

QString Backend::currentActionTargetRaw() const
{
    if (!m_effectiveTargetRaw.isEmpty())
        return m_effectiveTargetRaw;
    if (!m_selectedRoot.trimmed().isEmpty())
        return expandDisplayPath(m_selectedRoot);
    return QString();
}

void Backend::verifyInstall()
{
    const QString target = currentActionTargetRaw();
    if (target.isEmpty()) {
        setMessage(QString(), QStringLiteral("Selecione um jogo ou pasta com OptiScaler primeiro."));
        return;
    }
    QStringList args;
    args << QStringLiteral("--verify") << QStringLiteral("--json")
         << QStringLiteral("--optiscaler-dir") << target;
    start(args, Kind::Verify, QStringLiteral("Verificando arquivos…"), m_selectionGeneration, Chain::VerifyThenInspect);
}

void Backend::copyToClipboard(const QString &text)
{
    if (text.isEmpty())
        return;
    if (QClipboard *clip = QGuiApplication::clipboard()) {
        clip->setText(text);
        setMessage(QStringLiteral("Caminho copiado para a área de transferência."));
    }
}

void Backend::exportReport(const QString &inputPath)
{
    QString target = expandDisplayPath(inputPath);
    if (target.isEmpty()) {
        setMessage(QString(), QStringLiteral("Caminho de relatório vazio."));
        return;
    }
    if (QFileInfo(target).exists() || QFileInfo(target).isSymLink()) {
        setMessage(QString(), QStringLiteral("O relatório exige um arquivo novo (não sobrescreve existentes)."));
        return;
    }
    QJsonObject root;
    root.insert(QStringLiteral("tool"), QStringLiteral("xefg-rdna2-gui"));
    root.insert(QStringLiteral("doctor"), QJsonObject::fromVariantMap(m_doctor));
    root.insert(QStringLiteral("status"), QJsonObject::fromVariantMap(m_status));
    root.insert(QStringLiteral("inspection"), QJsonObject::fromVariantMap(m_targetInspection));
    root.insert(QStringLiteral("profiles"), QJsonObject::fromVariantMap(m_profiles));
    root.insert(QStringLiteral("games"), QJsonArray::fromVariantList(m_games));
    const QByteArray bytes = QJsonDocument(root).toJson(QJsonDocument::Indented);
    const QFileInfo info(target);
    if (!QDir().mkpath(info.absolutePath())) {
        setMessage(QString(), QStringLiteral("Não foi possível criar a pasta do relatório."));
        return;
    }
    QSaveFile file(target);
    if (!file.open(QIODevice::WriteOnly)) {
        setMessage(QString(), QStringLiteral("Não foi possível abrir o arquivo de relatório."));
        return;
    }
    file.write(sanitize(QString::fromUtf8(bytes)).toUtf8());
    file.setPermissions(QFile::ReadOwner | QFile::WriteOwner);
    if (!file.commit()) {
        setMessage(QString(), QStringLiteral("Não foi possível gravar o arquivo de relatório."));
        return;
    }
    QFile::setPermissions(target, QFile::ReadOwner | QFile::WriteOwner);
    appendLog(QStringLiteral("report written: ") + sanitize(target));
    setMessage(QStringLiteral("Relatório JSON exportado."));
}

void Backend::prepareOnline(bool withHost)
{
    if (m_busy || m_selectedInputRaw.isEmpty())
        return;
    m_actionName = QStringLiteral("online");
    m_actionRepair = false;
    start({withHost ? QStringLiteral("--prepare-with-optiscaler") : QStringLiteral("--prepare-online"),
           m_selectedInputRaw}, Kind::Action, QStringLiteral("Baixando e verificando dependências…"),
          m_selectionGeneration, Chain::InspectAfterAction);
}

void Backend::prepareInstall()
{
    prepareActionInternal(QStringLiteral("install"), m_kitPayloadDirRaw, QString(), m_kitDepsDirRaw, QString(), false, true, false);
}

void Backend::prepareManualInstall(const QString &payloadDir,
                                   const QString &payloadArchive,
                                   const QString &depsDir,
                                   const QString &mfgUnlocker,
                                   bool adoptExisting,
                                   bool offline)
{
    prepareActionInternal(QStringLiteral("install"), payloadDir, payloadArchive, depsDir, mfgUnlocker, adoptExisting, offline, false);
}

void Backend::prepareRepair()
{
    prepareActionInternal(QStringLiteral("install"), m_kitPayloadDirRaw, QString(), m_kitDepsDirRaw, QString(), false, true, true);
}

void Backend::prepareUpdate()
{
    if (!m_targetInspection.value(QStringLiteral("can_update")).toBool()) {
        const QString reason = m_targetInspection.value(QStringLiteral("transition_reason_pt")).toString();
        setMessage(QString(), reason.isEmpty()
                   ? QStringLiteral("Atualização bloqueada para o estado/versão atual.")
                   : reason);
        return;
    }
    prepareActionInternal(QStringLiteral("update"), m_kitPayloadDirRaw, QString(), m_kitDepsDirRaw, QString(), false, true, false);
}

void Backend::prepareRollback()
{
    prepareActionInternal(QStringLiteral("rollback"));
}

void Backend::prepareUninstall()
{
    prepareActionInternal(QStringLiteral("uninstall"));
}

void Backend::prepareActionInternal(const QString &action,
                                    const QString &payloadDir,
                                    const QString &payloadArchive,
                                    const QString &depsDir,
                                    const QString &mfgUnlocker,
                                    bool adoptExisting,
                                    bool offline,
                                    bool repair)
{
    if (m_busy) {
        setMessage(QString(), QStringLiteral("Outra operação já está em andamento."));
        return;
    }
    const QString target = currentActionTargetRaw();
    if (target.isEmpty()) {
        setMessage(QString(), QStringLiteral("Nenhuma pasta efetiva do OptiScaler selecionada."));
        return;
    }
    if ((action == QStringLiteral("install") || action == QStringLiteral("update"))
        && payloadDir.trimmed().isEmpty() && payloadArchive.trimmed().isEmpty()) {
        setMessage(QString(), QStringLiteral("Kit pessoal não disponível. Verifique a instalação ou use Avançado."));
        return;
    }
    QStringList args;
    args << (QStringLiteral("--") + action)
         << QStringLiteral("--optiscaler-dir") << target
         << QStringLiteral("--non-interactive")
         << QStringLiteral("--dry-run");
    if (!m_stateFingerprint.isEmpty())
        args << QStringLiteral("--expected-state-fingerprint") << m_stateFingerprint;
    if (action == QStringLiteral("install") || action == QStringLiteral("update")) {
        if (!payloadDir.trimmed().isEmpty())
            args << QStringLiteral("--payload-dir") << expandDisplayPath(payloadDir);
        if (!payloadArchive.trimmed().isEmpty())
            args << QStringLiteral("--payload-archive") << expandDisplayPath(payloadArchive);
        if (!depsDir.trimmed().isEmpty())
            args << QStringLiteral("--deps-dir") << expandDisplayPath(depsDir);
        if (!mfgUnlocker.trimmed().isEmpty())
            args << QStringLiteral("--mfg-unlocker") << expandDisplayPath(mfgUnlocker);
        if (offline)
            args << QStringLiteral("--offline");
        if (adoptExisting && action == QStringLiteral("install") && !repair)
            args << QStringLiteral("--adopt-existing");
        if (repair && action == QStringLiteral("install"))
            args << QStringLiteral("--repair");
    }

    m_actionName = action;
    m_actionTargetRaw = target;
    m_actionStateFingerprint = m_stateFingerprint;
    m_actionPayloadDir = payloadDir.trimmed().isEmpty() ? QString() : expandDisplayPath(payloadDir);
    m_actionPayloadArchive = payloadArchive.trimmed().isEmpty() ? QString() : expandDisplayPath(payloadArchive);
    m_actionDepsDir = depsDir.trimmed().isEmpty() ? QString() : expandDisplayPath(depsDir);
    m_actionMfgUnlocker = mfgUnlocker.trimmed().isEmpty() ? QString() : expandDisplayPath(mfgUnlocker);
    m_actionAdopt = adoptExisting;
    m_actionOffline = offline;
    m_actionRepair = repair;

    start(args, Kind::PrepareAction, QStringLiteral("Preparando prévia segura…"), m_selectionGeneration);
}

void Backend::queuePendingAction(const QString &action,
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
                                 quint64 generation)
{
    QVariantMap confirm;
    confirm.insert(QStringLiteral("active"), true);
    confirm.insert(QStringLiteral("action"), action);
    confirm.insert(QStringLiteral("repair"), repair);
    confirm.insert(QStringLiteral("target"), sanitize(targetDisplay));
    confirm.insert(QStringLiteral("targetRaw"), targetRaw);
    confirm.insert(QStringLiteral("stateFingerprint"), m_actionStateFingerprint);
    confirm.insert(QStringLiteral("gameName"), m_selectedGameName.isEmpty() ? sanitize(targetDisplay) : m_selectedGameName);
    confirm.insert(QStringLiteral("version"), m_kitInfo.value(QStringLiteral("version")).toString());
    confirm.insert(QStringLiteral("buildId"), m_kitInfo.value(QStringLiteral("build_id")).toString());
    confirm.insert(QStringLiteral("previousVersion"), m_targetInspection.value(QStringLiteral("installed_version")).toString());
    confirm.insert(QStringLiteral("previousBuildId"), m_targetInspection.value(QStringLiteral("installed_build_id")).toString());
    confirm.insert(QStringLiteral("rollbackDescription"), m_targetInspection.value(QStringLiteral("rollback_description")).toString());
    confirm.insert(QStringLiteral("depsCount"), m_kitInfo.value(QStringLiteral("deps_count")).toInt());
    confirm.insert(QStringLiteral("fileCount"), m_targetInspection.value(QStringLiteral("file_count")).toInt());
    confirm.insert(QStringLiteral("payloadDir"), payloadDir);
    confirm.insert(QStringLiteral("payloadArchive"), payloadArchive);
    confirm.insert(QStringLiteral("depsDir"), depsDir);
    confirm.insert(QStringLiteral("mfgUnlocker"), mfgUnlocker);
    confirm.insert(QStringLiteral("adoptExisting"), adoptExisting);
    confirm.insert(QStringLiteral("offline"), offline);
    confirm.insert(QStringLiteral("summaryLines"), summaryLines);
    confirm.insert(QStringLiteral("generation"), generation);
    m_pendingConfirm = confirm;
    emit pendingConfirmChanged();
    emit confirmReady();
}

void Backend::cancelConfirmation()
{
    if (m_pendingConfirm.isEmpty())
        return;
    m_pendingConfirm.clear();
    emit pendingConfirmChanged();
}

void Backend::confirmAndExecute()
{
    if (m_busy)
        return;
    if (!m_pendingConfirm.value(QStringLiteral("active")).toBool()) {
        setMessage(QString(), QStringLiteral("Nenhuma operação pendente para confirmar."));
        return;
    }
    const quint64 gen = m_pendingConfirm.value(QStringLiteral("generation")).toULongLong();
    if (gen != m_selectionGeneration) {
        cancelConfirmation();
        setMessage(QString(), QStringLiteral("O jogo selecionado mudou; confirme novamente."));
        return;
    }

    const QString action = m_pendingConfirm.value(QStringLiteral("action")).toString();
    const QString targetRaw = m_pendingConfirm.value(QStringLiteral("targetRaw")).toString();
    const QString expectedFp = m_pendingConfirm.value(QStringLiteral("stateFingerprint")).toString();
    const QString payloadDir = m_pendingConfirm.value(QStringLiteral("payloadDir")).toString();
    const QString payloadArchive = m_pendingConfirm.value(QStringLiteral("payloadArchive")).toString();
    const QString depsDir = m_pendingConfirm.value(QStringLiteral("depsDir")).toString();
    const QString mfgUnlocker = m_pendingConfirm.value(QStringLiteral("mfgUnlocker")).toString();
    const bool adoptExisting = m_pendingConfirm.value(QStringLiteral("adoptExisting")).toBool();
    const bool offline = m_pendingConfirm.value(QStringLiteral("offline")).toBool();
    const bool repair = m_pendingConfirm.value(QStringLiteral("repair")).toBool();

    cancelConfirmation();

    QStringList args;
    args << (QStringLiteral("--") + action)
         << QStringLiteral("--optiscaler-dir") << targetRaw
         << QStringLiteral("--non-interactive");
    if (!expectedFp.isEmpty())
        args << QStringLiteral("--expected-state-fingerprint") << expectedFp;
    if (action == QStringLiteral("install") || action == QStringLiteral("update")) {
        if (!payloadDir.isEmpty())
            args << QStringLiteral("--payload-dir") << payloadDir;
        if (!payloadArchive.isEmpty())
            args << QStringLiteral("--payload-archive") << payloadArchive;
        if (!depsDir.isEmpty())
            args << QStringLiteral("--deps-dir") << depsDir;
        if (!mfgUnlocker.isEmpty())
            args << QStringLiteral("--mfg-unlocker") << mfgUnlocker;
        if (offline)
            args << QStringLiteral("--offline");
        if (adoptExisting && action == QStringLiteral("install") && !repair)
            args << QStringLiteral("--adopt-existing");
        if (repair && action == QStringLiteral("install"))
            args << QStringLiteral("--repair");
    }

    QString stage = QStringLiteral("Aplicando operação…");
    Chain chain = Chain::InspectAfterAction;
    if (action == QStringLiteral("install")) {
        stage = repair ? QStringLiteral("Reparando instalação do XeFG…") : QStringLiteral("Instalando XeFG…");
        chain = Chain::VerifyThenInspect;
    } else if (action == QStringLiteral("update")) {
        stage = QStringLiteral("Atualizando XeFG…");
        chain = Chain::VerifyThenInspect;
    } else if (action == QStringLiteral("rollback")) {
        stage = QStringLiteral("Restaurando versão anterior…");
    } else if (action == QStringLiteral("uninstall")) {
        stage = QStringLiteral("Desinstalando XeFG…");
    }

    m_actionName = action;
    m_actionDryRun = false;
    m_actionRepair = repair;
    m_actionTargetRaw = targetRaw;
    m_pendingSuccessMsg.clear();
    start(args, Kind::Action, stage, m_selectionGeneration, chain);
}

void Backend::runAction(const QString &action,
                        const QString &payloadDir,
                        const QString &payloadArchive,
                        const QString &depsDir,
                        const QString &mfgUnlocker,
                        bool dryRun,
                        bool adoptExisting,
                        bool offline)
{
    const QString act = action.trimmed().toLower();
    if (act != QStringLiteral("install") && act != QStringLiteral("update")
        && act != QStringLiteral("rollback") && act != QStringLiteral("uninstall")) {
        setMessage(QString(), QStringLiteral("Ação não suportada."));
        return;
    }
    const QString target = currentActionTargetRaw();
    if (target.isEmpty()) {
        setMessage(QString(), QStringLiteral("Selecione um jogo ou pasta com OptiScaler primeiro."));
        return;
    }
    QStringList args;
    args << (QStringLiteral("--") + act)
         << QStringLiteral("--optiscaler-dir") << target
         << QStringLiteral("--non-interactive");
    if (act == QStringLiteral("install") || act == QStringLiteral("update")) {
        if (!payloadDir.trimmed().isEmpty())
            args << QStringLiteral("--payload-dir") << expandDisplayPath(payloadDir);
        if (!payloadArchive.trimmed().isEmpty())
            args << QStringLiteral("--payload-archive") << expandDisplayPath(payloadArchive);
        if (!depsDir.trimmed().isEmpty())
            args << QStringLiteral("--deps-dir") << expandDisplayPath(depsDir);
        if (!mfgUnlocker.trimmed().isEmpty())
            args << QStringLiteral("--mfg-unlocker") << expandDisplayPath(mfgUnlocker);
        if (offline)
            args << QStringLiteral("--offline");
        if (adoptExisting && act == QStringLiteral("install"))
            args << QStringLiteral("--adopt-existing");
    }
    if (dryRun)
        args << QStringLiteral("--dry-run");
    m_actionName = act;
    m_actionDryRun = dryRun;
    m_actionTargetRaw = target;
    const Chain chain = dryRun ? Chain::None
        : ((act == QStringLiteral("install") || act == QStringLiteral("update"))
           ? Chain::VerifyThenInspect : Chain::InspectAfterAction);
    start(args, Kind::Action, dryRun ? QStringLiteral("Simulando operação…") : QStringLiteral("Executando operação…"),
          m_selectionGeneration, chain);
}

QVariantMap Backend::sanitizeInspectionForUi(const QVariantMap &rawMap)
{
    QVariantMap clean = rawMap;
    clean.remove(QStringLiteral("game_dir_raw"));
    clean.remove(QStringLiteral("ini_path_raw"));
    clean.remove(QStringLiteral("effective_target_raw"));
    clean.remove(QStringLiteral("candidates_raw"));
    QVariantMap kit = clean.value(QStringLiteral("kit")).toMap();
    kit.remove(QStringLiteral("payload_dir_raw"));
    kit.remove(QStringLiteral("deps_dir_raw"));
    clean.insert(QStringLiteral("kit"), kit);
    return clean;
}

void Backend::handleJson(const QByteArray &data, quint64 jobGen)
{
    const QJsonDocument doc = QJsonDocument::fromJson(data);
    if (!doc.isObject()) {
        setMessage(QString(), QStringLiteral("Resposta JSON inválida do instalador."));
        return;
    }
    const QVariantMap map = doc.object().toVariantMap();
    switch (m_kind) {
    case Kind::Doctor:
        m_doctor = map;
        emit doctorChanged();
        break;
    case Kind::Status:
        if (jobGen != m_selectionGeneration)
            return;
        m_status = map;
        emit statusChanged();
        break;
    case Kind::Profiles:
        m_profiles = map;
        emit profilesChanged();
        break;
    case Kind::Games: {
        m_games = map.value(QStringLiteral("games")).toList();
        emit gamesChanged();

        // Preserve explicit selection by stable game_id if present.
        int matchIndex = -1;
        if (!m_selectedGameId.isEmpty()) {
            for (int i = 0; i < m_games.size(); ++i) {
                if (m_games.at(i).toMap().value(QStringLiteral("game_id")).toString() == m_selectedGameId) {
                    matchIndex = i;
                    break;
                }
            }
        }
        if (matchIndex >= 0) {
            m_selectedGameIndex = matchIndex;
            m_selectedGameName = m_games.at(matchIndex).toMap().value(QStringLiteral("name")).toString();
            m_selectedInputRaw = expandDisplayPath(m_games.at(matchIndex).toMap().value(QStringLiteral("game_dir")).toString());
            emit selectionChanged();
        } else if (m_selectedGameId.isEmpty() && m_selectedInputRaw.isEmpty() && m_games.size() == 1) {
            // Auto-select the sole detected game without relying on ComboBox.onActivated.
            const QVariantMap g = m_games.at(0).toMap();
            m_selectedGameIndex = 0;
            m_selectedGameId = g.value(QStringLiteral("game_id")).toString();
            m_selectedGameName = g.value(QStringLiteral("name")).toString();
            m_selectedInputRaw = expandDisplayPath(g.value(QStringLiteral("game_dir")).toString());
            emit selectionChanged();
        } else if (!m_selectedGameId.isEmpty() && matchIndex < 0) {
            // Previously selected game disappeared on refresh: clear cleanly.
            m_selectedGameIndex = -1;
            m_selectedGameId.clear();
            m_selectedGameName.clear();
            m_selectedInputRaw.clear();
            invalidateTargetState();
        }
        break;
    }
    case Kind::Inspect: {
        if (jobGen != m_selectionGeneration) {
            appendLog(QStringLiteral("[stale] descartando inspeção de seleção anterior"));
            return;
        }
        m_effectiveTargetRaw = map.value(QStringLiteral("effective_target_raw")).toString();
        m_effectiveTarget = map.value(QStringLiteral("effective_target")).toString();
        m_stateFingerprint = map.value(QStringLiteral("state_fingerprint")).toString();
        m_candidatesRaw.clear();
        for (const QVariant &v : map.value(QStringLiteral("candidates_raw")).toList())
            m_candidatesRaw.append(v.toString());
        m_candidatesDisplay.clear();
        for (const QVariant &v : map.value(QStringLiteral("candidates")).toList())
            m_candidatesDisplay.append(v.toString());
        const QVariantMap rawKit = map.value(QStringLiteral("kit")).toMap();
        m_kitPayloadDirRaw = rawKit.value(QStringLiteral("payload_dir_raw")).toString();
        m_kitDepsDirRaw = rawKit.value(QStringLiteral("deps_dir_raw")).toString();
        m_targetInspection = sanitizeInspectionForUi(map);
        m_kitInfo = m_targetInspection.value(QStringLiteral("kit")).toMap();
        setSelectedRoot(m_effectiveTarget);
        emit inspectionChanged();
        break;
    }
    case Kind::Verify:
        if (jobGen != m_selectionGeneration)
            return;
        m_lastVerifyPassed = (map.value(QStringLiteral("exit_code")).toInt() == 0);
        emit inspectionChanged();
        break;
    default:
        break;
    }
}

void Backend::onProcessError(QProcess::ProcessError error)
{
    Q_UNUSED(error);
    if (!m_busy)
        return;
    appendLog(QStringLiteral("process error: ") + m_process.errorString());
    setMessage(QString(), m_process.errorString());
    m_kind = Kind::None;
    m_chain = Chain::None;
    m_bootstrapMode = false;
    m_advancedLoading = false;
    setBusy(false);
}

void Backend::onProcessFinished(int exitCode, QProcess::ExitStatus exitStatus)
{
    const QByteArray out = m_process.readAllStandardOutput();
    const QByteArray err = m_process.readAllStandardError();
    const Kind kind = m_kind;
    const Chain chain = m_chain;
    const quint64 jobGen = m_activeGeneration;
    const bool ok = (exitStatus == QProcess::NormalExit && exitCode == 0);

    const bool targetScoped = (kind == Kind::Status || kind == Kind::Verify
                               || kind == Kind::Inspect || kind == Kind::PrepareAction
                               || kind == Kind::Action);
    if (targetScoped && jobGen != m_selectionGeneration) {
        appendLog(QStringLiteral("[stale] descartando resposta atrasada"));
        m_kind = Kind::None;
        m_chain = Chain::None;
        setBusy(false);
        return;
    }

    if (!out.isEmpty()) {
        const QString text = sanitize(QString::fromUtf8(out)).trimmed();
        if (!text.isEmpty() && kind != Kind::Inspect)
            appendLog(text);
    }
    if (!err.isEmpty()) {
        const QString text = sanitize(QString::fromUtf8(err)).trimmed();
        if (!text.isEmpty())
            appendLog(text);
    }

    const bool jsonExpected = (kind != Kind::Action && kind != Kind::PrepareAction);
    if (jsonExpected) {
        handleJson(out, jobGen);
    }

    QString firstErr;
    if (!err.isEmpty()) {
        firstErr = sanitize(QString::fromUtf8(err)).trimmed().split(QLatin1Char('\n')).first();
        firstErr.remove(QStringLiteral("[ERRO] "));
    }

    // Release busy flag before kicking off chained follow-ups.
    m_kind = Kind::None;
    m_chain = Chain::None;
    setBusy(false);

    if (kind == Kind::Games) {
        m_bootstrapMode = false;
        if (!m_selectedInputRaw.isEmpty()) {
            startInspect(m_selectedInputRaw, QStringLiteral("Verificando OptiScaler…"));
            return;
        }
        return;
    }

    if (kind == Kind::Inspect) {
        return;
    }

    if (kind == Kind::Doctor) {
        m_bootstrapDoctorDone = true;
        if (m_advancedLoading && m_profiles.isEmpty()) {
            m_advancedLoading = false;
            QStringList args;
            args << QStringLiteral("--list-profiles") << QStringLiteral("--json");
            start(args, Kind::Profiles, QStringLiteral("Carregando perfis…"), m_selectionGeneration, Chain::None, true);
            return;
        }
        m_advancedLoading = false;
        if (chain == Chain::Status && !currentActionTargetRaw().isEmpty()) {
            refreshStatus();
            return;
        }
        return;
    }

    if (kind == Kind::PrepareAction) {
        const QString action = m_actionName;
        m_actionName.clear();
        if (!ok) {
            setMessage(QString(), firstErr.isEmpty() ? QStringLiteral("Não foi possível preparar a operação.") : firstErr);
            return;
        }
        QStringList summary;
        for (const QString &line : sanitize(QString::fromUtf8(out)).split(QLatin1Char('\n'))) {
            const QString t = line.trimmed();
            if (t.startsWith(QStringLiteral("[INFO]")) || t.startsWith(QStringLiteral("[OK]"))
                || t.startsWith(QStringLiteral("- "))) {
                summary.append(t);
                if (summary.size() >= 8)
                    break;
            }
        }
        queuePendingAction(action, m_actionTargetRaw, m_effectiveTarget.isEmpty() ? m_actionTargetRaw : m_effectiveTarget,
                           m_actionPayloadDir, m_actionPayloadArchive, m_actionDepsDir,
                           m_actionMfgUnlocker, m_actionAdopt, m_actionOffline, m_actionRepair, summary, jobGen);
        return;
    }

    if (kind == Kind::Action) {
        const QString action = m_actionName;
        const bool wasRepair = m_actionRepair;
        m_actionName.clear();
        m_actionRepair = false;
        QString msg;
        if (ok) {
            if (action == QStringLiteral("online"))
                msg = QStringLiteral("Dependências prontas. Selecione Instalar XeFG para continuar.");
            else if (action == QStringLiteral("install"))
                msg = wasRepair ? QStringLiteral("XeFG reparado e verificado com sucesso.")
                                : QStringLiteral("XeFG instalado e verificado com sucesso.");
            else if (action == QStringLiteral("update"))
                msg = QStringLiteral("XeFG atualizado e verificado com sucesso.");
            else if (action == QStringLiteral("rollback"))
                msg = QStringLiteral("Versão anterior restaurada.");
            else if (action == QStringLiteral("uninstall"))
                msg = QStringLiteral("XeFG desinstalado. OptiScaler.ini e arquivos do jogo foram preservados.");
            else
                msg = QStringLiteral("Operação concluída.");
        } else {
            msg = firstErr.isEmpty() ? QStringLiteral("A operação falhou.") : firstErr;
            m_pendingSuccessMsg.clear();
            setMessage(QString(), msg);
            emit actionFinished(false, msg);
            if (!m_selectedInputRaw.isEmpty())
                startInspect(m_selectedInputRaw, QStringLiteral("Atualizando estado…"), true);
            return;
        }
        if (chain == Chain::VerifyThenInspect && !m_actionTargetRaw.isEmpty()) {
            // Do not declare final success until --verify succeeds.
            m_pendingSuccessMsg = msg;
            QStringList args;
            args << QStringLiteral("--verify") << QStringLiteral("--json")
                 << QStringLiteral("--optiscaler-dir") << m_actionTargetRaw;
            start(args, Kind::Verify, QStringLiteral("Verificando integridade…"), m_selectionGeneration,
                  Chain::VerifyThenInspect, true);
            return;
        }
        setMessage(msg);
        emit actionFinished(true, msg);
        if (chain == Chain::InspectAfterAction && !m_selectedInputRaw.isEmpty()) {
            startInspect(m_selectedInputRaw, QStringLiteral("Atualizando estado…"), true);
            return;
        }
        return;
    }

    if (kind == Kind::Verify) {
        const QString pending = m_pendingSuccessMsg;
        m_pendingSuccessMsg.clear();
        const QString msg = ok
            ? (pending.isEmpty() ? QStringLiteral("Instalação íntegra e verificada.") : pending)
            : (firstErr.isEmpty() ? QStringLiteral("A verificação pós-operação encontrou problemas.") : firstErr);
        setMessage(ok ? msg : QString(), ok ? QString() : msg);
        emit actionFinished(ok, msg);
        if (chain == Chain::VerifyThenInspect && !m_selectedInputRaw.isEmpty()) {
            startInspect(m_selectedInputRaw, QStringLiteral("Atualizando estado…"), true);
            return;
        }
        return;
    }
}

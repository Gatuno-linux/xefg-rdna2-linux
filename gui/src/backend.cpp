// SPDX-License-Identifier: GPL-3.0-or-later
#include "backend.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QStandardPaths>
#include <QProcessEnvironment>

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

QString Backend::repoRoot() const
{
    return m_root;
}

void Backend::setSelectedRoot(const QString &root)
{
    const QString trimmed = root.trimmed();
    if (trimmed == m_selectedRoot)
        return;
    m_selectedRoot = trimmed;
    emit selectedRootChanged();
}

void Backend::setBusy(bool value)
{
    if (m_busy == value)
        return;
    m_busy = value;
    emit busyChanged();
}

void Backend::setMessage(const QString &message, const QString &error)
{
    m_lastMessage = sanitize(message);
    m_lastError = sanitize(error);
    emit messageChanged();
}

QString Backend::sanitize(QString text) const
{
    const QString home = QDir::homePath();
    if (!home.isEmpty() && home != QStringLiteral("/"))
        text.replace(home, QStringLiteral("~"));
    return text;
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

void Backend::start(const QStringList &args, Kind kind, Chain chain)
{
    if (m_busy) {
        setMessage(QString(), QStringLiteral("another operation is running"));
        return;
    }
    const QString python = QStandardPaths::findExecutable(QStringLiteral("python3"));
    const QString script = m_root + QStringLiteral("/tools/install.py");
    if (python.isEmpty() || !QFileInfo::exists(script)) {
        setMessage(QString(), QStringLiteral("python3 or tools/install.py not found"));
        return;
    }
    m_kind = kind;
    m_chain = chain;
    setBusy(true);
    setMessage(QString(), QString());
    QStringList fullArgs;
    fullArgs << QStringLiteral("-B") << script << args;
    appendLog(QStringLiteral("$ python3 -B tools/install.py ") + args.join(QLatin1Char(' ')));
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.insert(QStringLiteral("PYTHONDONTWRITEBYTECODE"), QStringLiteral("1"));
    m_process.setProcessEnvironment(env);
    m_process.setWorkingDirectory(m_root);
    m_process.setProgram(python);
    m_process.setArguments(fullArgs);
    m_process.start();
}

void Backend::refresh()
{
    QStringList args;
    args << QStringLiteral("--doctor") << QStringLiteral("--json");
    start(args, Kind::Doctor, Chain::Status);
}

void Backend::refreshStatus()
{
    if (m_selectedRoot.trimmed().isEmpty()) {
        setMessage(QString(), QStringLiteral("select an OptiScaler root first"));
        return;
    }
    QStringList args;
    args << QStringLiteral("--status") << QStringLiteral("--json")
         << QStringLiteral("--optiscaler-dir") << m_selectedRoot.trimmed();
    start(args, Kind::Status);
}

void Backend::loadProfiles()
{
    QStringList args;
    args << QStringLiteral("--list-profiles") << QStringLiteral("--json");
    start(args, Kind::Profiles);
}

void Backend::loadGames()
{
    QStringList args;
    args << QStringLiteral("--list-games") << QStringLiteral("--json");
    const QString root = m_selectedRoot.trimmed();
    if (!root.isEmpty())
        args << QStringLiteral("--optiscaler-dir") << root;
    start(args, Kind::Games);
}

void Backend::verifyInstall()
{
    if (m_selectedRoot.trimmed().isEmpty()) {
        setMessage(QString(), QStringLiteral("select an OptiScaler root first"));
        return;
    }
    QStringList args;
    args << QStringLiteral("--verify") << QStringLiteral("--json")
         << QStringLiteral("--optiscaler-dir") << m_selectedRoot.trimmed();
    start(args, Kind::Verify);
}

void Backend::exportReport(const QString &inputPath)
{
    QString target = inputPath.trimmed();
    if (target.startsWith(QStringLiteral("~/")))
        target = QDir::homePath() + target.mid(1);
    if (target.isEmpty()) {
        setMessage(QString(), QStringLiteral("empty report path"));
        return;
    }
    if (QFileInfo(target).exists() || QFileInfo(target).isSymLink()) {
        setMessage(QString(), QStringLiteral("report requires a new file"));
        return;
    }
    QJsonObject root;
    root.insert(QStringLiteral("tool"), QStringLiteral("xefg-rdna2-gui"));
    root.insert(QStringLiteral("doctor"), QJsonObject::fromVariantMap(m_doctor));
    root.insert(QStringLiteral("status"), QJsonObject::fromVariantMap(m_status));
    root.insert(QStringLiteral("profiles"), QJsonObject::fromVariantMap(m_profiles));
    root.insert(QStringLiteral("games"), QJsonArray::fromVariantList(m_games));
    const QByteArray bytes = QJsonDocument(root).toJson(QJsonDocument::Indented);
    const QFileInfo info(target);
    if (!QDir().mkpath(info.absolutePath())) {
        setMessage(QString(), QStringLiteral("cannot create report directory"));
        return;
    }
    QSaveFile file(target);
    if (!file.open(QIODevice::WriteOnly)) {
        setMessage(QString(), QStringLiteral("cannot open report file"));
        return;
    }
    file.write(sanitize(QString::fromUtf8(bytes)).toUtf8());
    if (!file.commit()) {
        setMessage(QString(), QStringLiteral("cannot write report file"));
        return;
    }
    QFile::setPermissions(target, QFile::ReadOwner | QFile::WriteOwner);
    appendLog(QStringLiteral("report written: ") + sanitize(target));
    setMessage(QStringLiteral("report exported"));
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
        setMessage(QString(), QStringLiteral("unsupported action"));
        return;
    }
    if (m_selectedRoot.trimmed().isEmpty()) {
        setMessage(QString(), QStringLiteral("select an OptiScaler root first"));
        return;
    }
    QStringList args;
    args << (QStringLiteral("--") + act)
         << QStringLiteral("--optiscaler-dir") << m_selectedRoot.trimmed()
         << QStringLiteral("--non-interactive");
    if (act == QStringLiteral("install") || act == QStringLiteral("update")) {
        if (!payloadDir.trimmed().isEmpty())
            args << QStringLiteral("--payload-dir") << payloadDir.trimmed();
        if (!payloadArchive.trimmed().isEmpty())
            args << QStringLiteral("--payload-archive") << payloadArchive.trimmed();
        if (!depsDir.trimmed().isEmpty())
            args << QStringLiteral("--deps-dir") << depsDir.trimmed();
        if (!mfgUnlocker.trimmed().isEmpty())
            args << QStringLiteral("--mfg-unlocker") << mfgUnlocker.trimmed();
        if (offline)
            args << QStringLiteral("--offline");
        if (adoptExisting && act == QStringLiteral("install"))
            args << QStringLiteral("--adopt-existing");
    }
    if (dryRun)
        args << QStringLiteral("--dry-run");
    m_actionName = act;
    m_actionDryRun = dryRun;
    start(args, Kind::Action, (dryRun ? Chain::None : Chain::Status));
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
    setBusy(false);
}

void Backend::handleJson(const QByteArray &data, bool allowNonZero)
{
    Q_UNUSED(allowNonZero);
    const QJsonDocument doc = QJsonDocument::fromJson(data);
    if (!doc.isObject()) {
        setMessage(QString(), QStringLiteral("invalid JSON from backend"));
        return;
    }
    const QVariantMap map = doc.object().toVariantMap();
    switch (m_kind) {
    case Kind::Doctor: {
        m_doctor = map;
        emit doctorChanged();
        if (m_selectedRoot.trimmed().isEmpty()) {
            const QVariantMap env = m_doctor.value(QStringLiteral("environment")).toMap();
            const QVariantList candidates = env.value(QStringLiteral("optiscaler_candidates")).toList();
            QString preferred;
            for (const QVariant &entry : candidates) {
                const QVariantMap item = entry.toMap();
                if (item.value(QStringLiteral("installed_state")).toBool()) {
                    preferred = item.value(QStringLiteral("path")).toString();
                    break;
                }
            }
            if (preferred.isEmpty() && !candidates.isEmpty())
                preferred = candidates.first().toMap().value(QStringLiteral("path")).toString();
            if (!preferred.isEmpty())
                setSelectedRoot(preferred);
        }
        break;
    }
    case Kind::Status:
        m_status = map;
        emit statusChanged();
        break;
    case Kind::Profiles:
        m_profiles = map;
        emit profilesChanged();
        break;
    case Kind::Games:
        m_games = map.value(QStringLiteral("games")).toList();
        emit gamesChanged();
        break;
    case Kind::Verify:
    case Kind::Action:
        break;
    default:
        break;
    }
}

void Backend::finishAction(bool ok, const QString &message)
{
    setBusy(false);
    if (!m_actionName.isEmpty()) {
        const QString action = m_actionName;
        m_actionName.clear();
        emit actionFinished(ok, sanitize(message.isEmpty() ? action : message));
    }
}

void Backend::onProcessFinished(int exitCode, QProcess::ExitStatus exitStatus)
{
    const QByteArray out = m_process.readAllStandardOutput();
    const QByteArray err = m_process.readAllStandardError();
    const bool jsonExpected = (m_kind != Kind::Action);
    const Kind kind = m_kind;
    if (!out.isEmpty()) {
        const QString text = sanitize(QString::fromUtf8(out)).trimmed();
        if (!text.isEmpty())
            appendLog(text);
    }
    if (!err.isEmpty()) {
        const QString text = sanitize(QString::fromUtf8(err)).trimmed();
        if (!text.isEmpty()) {
            appendLog(text);
            setMessage(m_lastMessage, text.split(QLatin1Char('\n')).first());
        }
    }
    const bool ok = (exitStatus == QProcess::NormalExit && exitCode == 0);
    if (jsonExpected) {
        handleJson(out, !ok);
        if (!m_lastError.isEmpty() && ok)
            setMessage(m_lastMessage, QString());
    }
    if (kind == Kind::Doctor) {
        if (ok || !m_doctor.isEmpty()) {
            if (m_chain == Chain::Status && !m_selectedRoot.trimmed().isEmpty()) {
                m_chain = Chain::None;
                m_busy = false; // allow chaining without an error
                refreshStatus();
                return;
            }
        }
    } else if (kind == Kind::Action) {
        QString message;
        if (!out.isEmpty()) {
            const QJsonDocument doc = QJsonDocument::fromJson(out);
            if (doc.isObject()) {
                const QVariantMap map = doc.object().toVariantMap();
                message = map.value(QStringLiteral("error")).toString();
            }
        }
        if (message.isEmpty() && !err.isEmpty())
            message = QString::fromUtf8(err).trimmed().split(QLatin1Char('\n')).first();
        if (message.isEmpty())
            message = ok ? QStringLiteral("operation completed") : QStringLiteral("operation failed");
        const bool chain = (m_chain == Chain::Status && !m_actionDryRun);
        m_kind = Kind::None;
        m_chain = Chain::None;
        m_busy = false;
        const QString action = m_actionName;
        m_actionName.clear();
        setBusy(false);
        emit actionFinished(ok, sanitize(message));
        if (chain && !m_selectedRoot.trimmed().isEmpty())
            refreshStatus();
        else {
            setBusy(false);
            emit busyChanged();
        }
        Q_UNUSED(action);
        return;
    } else if (kind == Kind::Verify) {
        const QString message = ok ? QStringLiteral("verification passed") : QStringLiteral("verification reported problems");
        m_kind = Kind::None;
        setBusy(false);
        emit actionFinished(ok, message);
        return;
    }
    m_kind = Kind::None;
    m_chain = Chain::None;
    setBusy(false);
}

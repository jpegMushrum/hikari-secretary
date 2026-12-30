"""Read-only validation of the standalone Compose stacks (requires Docker Compose)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class ProductionComposeTests(unittest.TestCase):
    def compose_config(self, filename, *options, settings=None, backend_env=''):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / '.env').write_text('BOT_ENV_TEST_MARKER=from-root-file\n')
            (project / 'backend').mkdir()
            (project / 'backend' / '.env').write_text(backend_env)
            result = subprocess.run([
                'docker', 'compose', '--project-directory', str(project),
                '--env-file', str(root / '.env.example'), '-f', str(root / filename),
                *options, 'config', '--format', 'json',
            ], cwd=project, env={**os.environ, 'SUPERADMIN_TELEGRAM_ID': '111', **(settings or {})}, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_support_contact_is_forwarded_to_backend_in_both_stacks(self):
        settings = {'SUPPORT_ADMIN_USERNAME': '@support_admin', 'FIRST_VISIT_ADMIN_USERNAME': 'pass_admin'}
        for filename in ('docker-compose.bot-local.yml', 'docker-compose.production.yml'):
            with self.subTest(filename=filename):
                backend = self.compose_config(filename, settings=settings)['services']['backend']
                for key, value in settings.items():
                    self.assertEqual(backend['environment'].get(key), value)

    def test_local_ai_uses_configured_provider_target_and_schedule(self):
        settings = {
            'DEEPSEEK_API_KEY': 'local-test-key',
            'DEEPSEEK_MODEL': 'local-test-model',
            'AI_TOPIC_TARGET_KEY': 'local-test-target',
            'AI_TOPIC_AUTO_PUBLISH_TIME': '19:45',
            'TIMEZONE': 'UTC',
        }
        services = self.compose_config('docker-compose.bot-local.yml', settings=settings)['services']
        for name, value in settings.items():
            self.assertEqual(services['backend']['environment'].get(name), value)
        self.assertEqual(services['bot']['environment']['BOT_ENV_TEST_MARKER'], 'from-root-file')
        for name in ('AI_TOPIC_TARGET_KEY', 'AI_TOPIC_AUTO_PUBLISH_TIME'):
            self.assertNotIn(name, services['bot']['environment'])

    def test_local_stack_is_standalone_and_preserves_data_locations(self):
        root = Path(__file__).resolve().parents[1]
        config = self.compose_config('docker-compose.bot-local.yml')
        self.assertEqual(config['name'], 'hikari-miniapp-dev')
        services = config['services']
        self.assertEqual(set(services), {'database', 'migrate', 'backend', 'gateway', 'miniapp', 'bot', 'mascot-storage'})
        self.assertFalse(services['mascot-storage'].get('ports'))
        self.assertEqual(services['backend']['depends_on']['mascot-storage']['condition'], 'service_healthy')
        self.assertEqual(services['backend']['depends_on']['migrate']['condition'], 'service_completed_successfully')
        self.assertEqual(services['backend']['environment']['DATABASE_URL'], services['migrate']['environment']['DATABASE_URL'])
        db_name = services['database']['environment']['POSTGRES_DB']
        self.assertIn(f'/{db_name}?', services['backend']['environment']['DATABASE_URL'])
        self.assertEqual(config['volumes']['postgres_data']['name'], 'hikari-miniapp-dev_postgres_data')
        self.assertEqual({int(p['published']) for p in services['miniapp']['ports']}, {5173, 5175})
        self.assertTrue(all(p['host_ip'] == '127.0.0.1' for p in services['miniapp']['ports']))
        self.assertEqual(services['backend']['environment']['WEB_ORIGIN'], 'https://dev.hikari-club.com:5175')
        self.assertEqual(services['miniapp']['build']['target'], 'local')
        self.assertEqual(sorted(p.name for p in root.glob('*compose*.yml')), ['docker-compose.bot-local.yml', 'docker-compose.production.yml'])

    def test_owner_is_separate_from_initial_administrators(self):
        for filename in ('docker-compose.bot-local.yml', 'docker-compose.production.yml'):
            config = self.compose_config(filename, settings={
                'SUPERADMIN_TELEGRAM_ID': '555', 'ADMIN_IDS': '777,888', 'ADMIN_TELEGRAM_IDS': '',
            })
            env = config['services']['backend']['environment']
            self.assertEqual(env['SUPERADMIN_TELEGRAM_ID'], '555')
            self.assertEqual(env.get('ADMIN_TELEGRAM_IDS') or env.get('LEGACY_BOT_ADMIN_IDS'), '777,888')

    def test_backend_legacy_list_takes_precedence_over_the_bot_list(self):
        config = self.compose_config('docker-compose.bot-local.yml', settings={
            'ADMIN_TELEGRAM_IDS': '999', 'ADMIN_IDS': '888',
        })
        self.assertEqual(config['services']['backend']['environment']['ADMIN_TELEGRAM_IDS'], '999')

    def test_production_preserves_legacy_backend_alias(self):
        config = self.compose_config('docker-compose.production.yml', settings={'ADMIN_IDS': '888'},
                                     backend_env='ADMIN_IDS=999\n')
        env = config['services']['backend']['environment']
        self.assertEqual(env['ADMIN_IDS'], '999')
        self.assertEqual(env['LEGACY_BOT_ADMIN_IDS'], '888')

    def test_nginx_template_keeps_runtime_variables_and_requires_certificate(self):
        root = Path(__file__).resolve().parents[1]
        template = root / 'deploy' / 'nginx.production.conf.template'
        script = """
envsubst '${MINIAPP_DOMAIN} ${MINIAPP_HTTPS_PORT} ${WEB_DOMAIN}' < /template > /etc/nginx/conf.d/default.conf
cat /etc/nginx/conf.d/default.conf
nginx -t
"""
        result = subprocess.run([
            'docker', 'run', '--rm', '--entrypoint', 'sh',
            '--add-host', 'backend:127.0.0.1',
            '-e', 'MINIAPP_DOMAIN=hikari.jpegmushrum.ru', '-e', 'MINIAPP_HTTPS_PORT=8443',
            '-e', 'WEB_DOMAIN=club.test',
            '--mount', f'type=bind,source={template},target=/template,readonly',
            'nginx:1.28-alpine', '-ec', script,
        ], check=False, capture_output=True, text=True)
        self.assertIn('server_name hikari.jpegmushrum.ru club.test;', result.stdout)
        self.assertIn('https://$host:8443$request_uri', result.stdout)
        self.assertIn('try_files $uri', result.stdout)
        self.assertNotIn('${MINIAPP_', result.stdout)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('cannot load certificate', result.stderr)
        self.assertIn('/etc/hikari/tls/fullchain.pem', result.stderr)

    def test_web_and_miniapp_use_distinct_credentials_on_the_same_https_port(self):
        template = Path(__file__).with_name('nginx.production.conf.template').resolve()
        services = self.production_services(settings={
            'WEB_DOMAIN': 'club.test', 'MINIAPP_DOMAIN': 'mini.club.test', 'MINIAPP_HTTPS_PORT': '8443',
        })
        self.assertEqual(services['backend']['environment']['WEB_ORIGIN'], 'https://club.test:8443')
        self.assertEqual(services['bot']['environment']['MINIAPP_URL'], 'https://mini.club.test:8443')
        env = services['miniapp']['environment']
        # Isolated container with a loopback upstream that echoes the forwarded headers.
        script = r"""
/docker-entrypoint.d/20-envsubst-on-templates.sh
echo '<head></head>' > /usr/share/nginx/html/index.html
cat > /etc/nginx/conf.d/mock.conf <<'EOF'
server {
    listen 8080;
    access_log off;
    return 200 "$http_host|$http_authorization|$http_cookie|$http_origin|$http_x_hikari_csrf";
}
EOF
nginx
curl -fsS http://127.0.0.1/healthz | grep -q '^ok$'
request() {
    domain=$1
    url="https://$domain$2"
    shift 2
    curl -sS --resolve "$domain:443:127.0.0.1" --cacert /etc/hikari/tls/fullchain.pem \
        -H "Host: $domain:8443" -H 'Authorization: tma init' -H 'Cookie: sid=test' \
        -H "Origin: https://$domain:8443" -H 'X-Hikari-CSRF: token' "$url" "$@"
}
for host in club.test mini.club.test; do
    curl -sS -H "Host: $host" -I http://127.0.0.1/events | grep -q "Location: https://$host:8443/events"
    request "$host" /events -i > "/tmp/$host"
    for path in /internal/secret /api/dev/user /api/v1/auth/other /api/v1/auth/telegram/extra; do
        test "$(request "$host" "$path" -o /dev/null -w '%{http_code}')" = 404
    done
done
grep -q '<meta name="hikari-mode" content="web"></head>' /tmp/club.test
grep -q 'X-Frame-Options: DENY' /tmp/club.test
grep -q '<head></head>' /tmp/mini.club.test
if grep -q 'X-Frame-Options' /tmp/mini.club.test; then exit 1; fi
for path in /api/v1/admin/me /api/v1/member/me; do
    test "$(request club.test "$path")" = 'club.test:8443||sid=test|https://club.test:8443|token'
    test "$(request mini.club.test "$path")" = 'mini.club.test:8443|tma init||https://mini.club.test:8443|token'
done
for path in telegram 'telegram/callback?code=private-code&state=private-state' logout; do
    request club.test "/api/v1/auth/$path" -fi > /tmp/response
    grep -q 'Cache-Control: no-store' /tmp/response
    grep -q 'sid=test' /tmp/response
    test "$(request mini.club.test "/api/v1/auth/$path" -o /dev/null -w '%{http_code}')" = 404
done
"""
        openssl = shutil.which('openssl') or 'C:/Program Files/Git/usr/bin/openssl.exe'
        with tempfile.TemporaryDirectory() as tls:
            subprocess.run([
                openssl, 'req', '-x509', '-nodes', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1',
                '-subj', '/CN=club.test', '-addext', 'subjectAltName=DNS:club.test,DNS:mini.club.test',
                '-days', '1', '-keyout', 'privkey.pem', '-out', 'fullchain.pem',
            ], cwd=tls, check=True, capture_output=True)
            result = subprocess.run([
                'docker', 'run', '--rm', '--network', 'none', '--add-host', 'backend:127.0.0.1',
                *[arg for key, value in env.items() for arg in ('-e', f'{key}={value}')],
                '--mount', f'type=bind,source={template},target=/etc/nginx/templates/default.conf.template,readonly',
                '--mount', f'type=bind,source={tls},target=/etc/hikari/tls,readonly',
                'nginx:1.28-alpine', 'sh', '-ec', script,
            ], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for secret in ('private-code', 'private-state'):
            self.assertNotIn(secret, result.stdout + result.stderr)

    def production_services(self, *profile_options, settings=None):
        return self.compose_config('docker-compose.production.yml', *profile_options, settings=settings)['services']

    def test_production_uses_the_release_images_for_all_application_services(self):
        refs = {name: f"ghcr.io/example/hikari-secretary-{name}@sha256:{'a' * 64}"
                for name in ('backend', 'bot', 'miniapp')}
        services = self.production_services(settings={f'{k.upper()}_IMAGE': v for k, v in refs.items()})
        for name, ref in refs.items():
            self.assertEqual(services[name]['image'], ref)
        self.assertEqual(services['backend-migrate']['image'], refs['backend'])

    def test_production_contract(self):
        services = self.production_services()
        self.assertEqual(set(services), {'database', 'backend-migrate', 'backend', 'bot', 'miniapp'})
        self.assertEqual(services['backend']['depends_on']['backend-migrate']['condition'], 'service_completed_successfully')
        self.assertEqual(services['bot']['depends_on']['backend']['condition'], 'service_healthy')
        for service in ['database', 'backend', 'bot']:
            self.assertFalse(services[service].get('ports'))
        web = services['miniapp']
        self.assertEqual({int(p['published']) for p in web['ports']}, {880, 8443})
        self.assertEqual(services['bot']['environment']['MINIAPP_URL'], 'https://miniapp.hikari-club.com:8443')

    def test_journal_tags_are_scoped_to_the_production_project(self):
        for project in ('hikari-secretary', 'isolated-restore'):
            config = self.compose_config('docker-compose.production.yml', '--profile', 'legacy-import',
                                         settings={'COMPOSE_PROJECT_NAME': project, 'HIKARI_LOG_DRIVER': 'journald'})
            for name, service in config['services'].items():
                self.assertEqual(service['logging'], {'driver': 'journald', 'options': {'tag': f'{project}/{name}'}})

    def test_legacy_import_is_opt_in_and_defaults_to_dry_run(self):
        services = self.production_services('--profile', 'legacy-import')
        importer = services['backend-import']
        snapshot = services['legacy-snapshot']
        self.assertEqual(importer['profiles'], ['legacy-import'])
        self.assertEqual(snapshot['profiles'], ['legacy-import'])
        self.assertNotEqual(importer['image'], services['backend']['image'])
        self.assertEqual(importer['build']['dockerfile'], 'Dockerfile.import-legacy')
        self.assertEqual(importer['build']['context'], services['backend']['build']['context'])
        # The exec entrypoint lets a compose run override supply --apply explicitly.
        self.assertEqual(Path(importer['build']['context']).name, 'backend')
        dockerfile = Path(__file__).resolve().parents[1] / 'backend' / importer['build']['dockerfile']
        entrypoint = next(line for line in dockerfile.read_text().splitlines() if line.startswith('ENTRYPOINT '))
        self.assertEqual(json.loads(entrypoint.removeprefix('ENTRYPOINT ')), ['/app/import-legacy'])
        self.assertIsNone(importer.get('entrypoint'))
        self.assertEqual(importer['command'], ['--sqlite', '/legacy/bot.sqlite3', '--json'])
        source = next(v for v in importer['volumes'] if v['target'] == '/legacy')
        self.assertEqual(source['source'], 'legacy_snapshot')
        self.assertTrue(source['read_only'])
        for dependency in ['legacy-snapshot', 'backend-migrate']:
            self.assertEqual(importer['depends_on'][dependency]['condition'], 'service_completed_successfully')
        self.assertEqual(importer['depends_on']['database']['condition'], 'service_healthy')
        sqlite_source = next(v for v in snapshot['volumes'] if v['target'] == '/source')
        self.assertTrue(sqlite_source['read_only'])

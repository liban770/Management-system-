import express from 'express';
import session from 'express-session';
import cookieParser from 'cookie-parser';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { store, badgeClass, formatLabel } from './src/store.js';
import { hasRole, navFor } from './src/auth.js';
import { router } from './src/routes.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const app = express();
const PORT = Number(process.env.PORT || 3000);
const HOST = '0.0.0.0';

app.set('trust proxy', 1);
app.set('view engine', 'ejs');
app.set('views', path.join(__dirname, 'views'));

app.use(express.urlencoded({ extended: true }));
app.use(express.json());
app.use(cookieParser());
app.use(
  session({
    secret: process.env.SESSION_SECRET || 'dev-insecure-key-change-me-in-production',
    resave: false,
    saveUninitialized: false,
    cookie: {
      httpOnly: true,
      sameSite: 'lax',
      maxAge: 8 * 60 * 60 * 1000,
    },
  })
);

// Serve existing Precision Academic Modernism stylesheet and static assets unchanged
app.use('/static', express.static(path.join(__dirname, 'static')));

// Attach authenticated user & template locals
app.use((req, res, next) => {
  const userId = req.session?.userId;
  const user = userId ? store.users.find((u) => u.id === userId && u.is_active) : null;
  req.user = user || null;

  const messages = req.session?.messages || [];
  if (req.session) req.session.messages = [];

  res.locals.user = req.user;
  res.locals.institution = store.institution;
  res.locals.nav = req.user ? navFor(req.user, req.path) : [];
  res.locals.unread_count = req.user
    ? store.notifications.filter((n) => n.userId === req.user.id && !n.read).length
    : 0;
  res.locals.messages = messages;
  res.locals.badgeClass = badgeClass;
  res.locals.formatLabel = formatLabel;
  res.locals.hasRole = (roles) => hasRole(req.user, ...(Array.isArray(roles) ? roles : [roles]));
  res.locals.currentPath = req.path;
  next();
});

app.use('/', router);

// 404 fallback
app.use((req, res) => {
  if (req.path.startsWith('/api/')) {
    return res.status(501).json({ error: 'Not yet migrated' });
  }
  return res.status(404).render('error', {
    title: 'Not Found',
    crumb: '404',
    code: 404,
    heading: 'Page not found',
    message: 'The requested institutional record or route could not be found.',
  });
});

app.listen(PORT, HOST, () => {
  console.log(`UniversityOS listening on http://${HOST}:${PORT}`);
});

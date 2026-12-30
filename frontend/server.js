import { createReadStream, promises as fs } from 'node:fs'
import { createServer } from 'node:http'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import httpProxy from 'http-proxy'

const frontendDirectory = path.dirname(fileURLToPath(import.meta.url))
const distDirectory = path.resolve(frontendDirectory, 'dist')
const indexPath = path.join(distDirectory, 'index.html')
const proxy = httpProxy.createProxyServer({
  target: 'http://127.0.0.1:8000',
  changeOrigin: false,
})

const contentTypes = {
  '.css': 'text/css; charset=utf-8',
  '.html': 'text/html; charset=utf-8',
  '.ico': 'image/x-icon',
  '.jpeg': 'image/jpeg',
  '.jpg': 'image/jpeg',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
  '.txt': 'text/plain; charset=utf-8',
  '.wasm': 'application/wasm',
  '.webp': 'image/webp',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
}

function sendText(response, statusCode, message, method) {
  const body = Buffer.from(message)
  response.writeHead(statusCode, {
    'Cache-Control': 'no-store',
    'Content-Length': body.length,
    'Content-Type': 'text/plain; charset=utf-8',
    'X-Content-Type-Options': 'nosniff',
  })
  response.end(method === 'HEAD' ? undefined : body)
}

function isWithinDist(filePath) {
  const relativePath = path.relative(distDirectory, filePath)
  return (
    relativePath !== '..' &&
    !relativePath.startsWith(`..${path.sep}`) &&
    !path.isAbsolute(relativePath)
  )
}

async function serveFile(filePath, request, response) {
  const fileInfo = await fs.stat(filePath)
  if (!fileInfo.isFile()) {
    return false
  }

  response.writeHead(200, {
    'Cache-Control': 'no-cache',
    'Content-Length': fileInfo.size,
    'Content-Type':
      contentTypes[path.extname(filePath).toLowerCase()] ??
      'application/octet-stream',
    'X-Content-Type-Options': 'nosniff',
  })

  if (request.method === 'HEAD') {
    response.end()
    return true
  }

  const stream = createReadStream(filePath)
  stream.on('error', (error) => {
    console.error('Static file response failed:', error.code ?? error.name)
    if (response.headersSent) {
      response.destroy()
    } else {
      sendText(response, 500, 'Unable to serve the requested file.', request.method)
    }
  })
  stream.pipe(response)
  return true
}

proxy.on('error', (error, request, response) => {
  console.error('Demo API proxy failed:', error.code ?? error.name)
  if (response.headersSent) {
    response.destroy()
    return
  }
  sendText(response, 502, 'Demo API is unavailable.', request.method)
})

try {
  await fs.access(indexPath)
} catch {
  throw new Error('Built frontend not found; run the frontend build first.')
}

const server = createServer((request, response) => {
  let pathname
  try {
    pathname = new URL(request.url ?? '/', 'http://localhost').pathname
  } catch {
    sendText(response, 400, 'Invalid request path.', request.method)
    return
  }

  if (pathname === '/demo' || pathname.startsWith('/demo/')) {
    proxy.web(request, response)
    return
  }

  if (request.method !== 'GET' && request.method !== 'HEAD') {
    response.setHeader('Allow', 'GET, HEAD')
    sendText(response, 405, 'Method not allowed.', request.method)
    return
  }

  let decodedPath
  try {
    decodedPath = decodeURIComponent(pathname)
  } catch {
    sendText(response, 400, 'Invalid request path.', request.method)
    return
  }

  if (decodedPath.includes('\0') || decodedPath.includes('\\')) {
    sendText(response, 400, 'Invalid request path.', request.method)
    return
  }

  const requestedFile =
    decodedPath === '/'
      ? indexPath
      : path.resolve(distDirectory, `.${decodedPath}`)
  if (!isWithinDist(requestedFile)) {
    sendText(response, 403, 'Forbidden.', request.method)
    return
  }

  void serveFile(requestedFile, request, response)
    .then((served) => {
      if (served) {
        return
      }

      if (request.headers.accept?.toLowerCase().includes('text/html')) {
        return serveFile(indexPath, request, response)
      }

      sendText(response, 404, 'Not found.', request.method)
    })
    .catch((error) => {
      if (error.code === 'ENOENT' || error.code === 'ENOTDIR') {
        if (request.headers.accept?.toLowerCase().includes('text/html')) {
          void serveFile(indexPath, request, response).catch(() => {
            sendText(response, 500, 'Unable to serve the application.', request.method)
          })
          return
        }
        sendText(response, 404, 'Not found.', request.method)
        return
      }

      console.error('Static file lookup failed:', error.code ?? error.name)
      sendText(response, 500, 'Unable to serve the requested file.', request.method)
    })
})

server.listen(4173, '127.0.0.1', () => {
  console.log('Frontend server listening on http://127.0.0.1:4173')
})

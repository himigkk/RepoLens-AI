import uvicorn
if __name__ == '__main__':
    uvicorn.run('repolens.main:app', host='127.0.0.1', port=8765)

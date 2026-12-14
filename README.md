# CortesByLRM Studio

Estúdio próprio de cortes verticais, com interface web, motor FFmpeg e biblioteca local. Produção **sem aparecer**, com vídeos próprios/licenciados ou campanhas autorizadas.

> V0.2 em branch de desenvolvimento. Não é um serviço publicado na internet. A integração com YouTube/TikTok/Instagram, monitor de lives e monetização automatizada **ainda não existem**. Há controle financeiro **manual** em SQLite. Transcrição local é opcional e exige o whisper.cpp instalado.

## Iniciar no Windows

Com **Python 3.10+**, **FFmpeg** e **FFprobe** no PATH, abra a pasta do projeto e dê dois cliques no arquivo `INICIAR_STUDIO_WINDOWS.bat`. O arquivo cria o ambiente virtual se necessário, instala as dependências Python gratuitas e abre `http://127.0.0.1:8788`.

Este script ainda não foi testado em uma máquina Windows física. Não instala o FFmpeg sozinho e não abre o serviço para a internet. Ele apenas inicia o programa local.

## Executar a versão Studio (Python 3.10+)

1. Instale Python, FFmpeg e FFprobe na máquina que vai processar os vídeos.
2. Baixe o projeto ou use Git:

~~~bash
git clone https://github.com/lrm-lgtm/CortesByLRM.git
cd CortesByLRM
git switch feat/studio-web-v02-2026-12
python -m venv .venv
~~~

3. Ative o ambiente virtual:
   - Windows PowerShell: .venv\Scripts\Activate.ps1
   - Linux/macOS: source .venv/bin/activate

4. Instale e execute:

~~~bash
python -m pip install -e ".[studio]"
cortesbylrm-studio
~~~

5. Abra **http://127.0.0.1:8788** no navegador da mesma máquina.

O arquivo de mídia e o projeto ficam em ~/.cortesbylrm/projects/ (ou no diretório definido pela variável CORTESBYLRM_DATA). Arquivos locais nunca são enviados pelo aplicativo a provedores externos. A interface exige referência da autorização, mas não valida juridicamente seu conteúdo.

## Primeiro corte
- Clique em **Novo projeto** e envie um MP4 próprio ou autorizado (até 512 MiB).
- Inclua SRT em UTF-8, se tiver; não existe transcrição automática integrada ainda.
- Abra o vídeo, selecione o trecho na timeline e ajuste fit/fill.
- Revise as legendas, salve, marque a confirmação editorial e exporte.
- Ao terminar, clique em **Baixar vídeo pronto**. A saída final é 1080×1920 H.264/AAC (quando existe áudio), com legenda embutida se o projeto tiver SRT.

### Transcrição automática opcional, sem assinatura

Para habilitar o botão **Transcrever áudio com Whisper local**, instale [whisper.cpp](https://github.com/ggml-org/whisper.cpp), seu executável `whisper-cli` e um modelo GGML **multilíngue**, como `ggml-base.bin`. Os modelos `*.en.bin` são voltados ao inglês e não devem ser usados para o português.

Defina a variável de ambiente `CORTESBYLRM_WHISPER_MODEL` para o caminho completo do modelo. Se o comando `whisper-cli` não estiver no PATH, defina também `CORTESBYLRM_WHISPER_CLI` para o executável. Reinicie o Studio. O status do Whisper aparecerá no editor.

O Studio extrai WAV mono de 16 kHz e pede ao CLI um SRT em português. É necessário conferir ortografia, nomes, sincronismo e sentido antes de publicar. A integração beta aceita vídeos de até 15 minutos; não baixa modelos nem envia áudio a serviços externos.

A prévia do browser é aproximada: as legendas embutidas e o recorte real são aplicados pelo FFmpeg. É necessário verificar o MP4 final antes de publicar.

## Testes

~~~bash
python -m pip install -e ".[studio,test]"
python -m unittest discover -s tests -v
~~~

O conjunto inclui geração de um vídeo sintético com FFmpeg, teste da API e uma renderização real. CI GitHub Actions verifica o mesmo fluxo.

## Monetização (controle manual)

Acesse **Monetização** pelo menu. Registre URL, campanha, plataforma, visualizações totais/elegíveis e o valor acordado. Quando o pagamento for aprovado ou recebido, atualize **o mesmo registro**, sem cadastrar a URL novamente.

O sistema soma em **Recebido** somente registros com status `paid`. Para registrar como pago, preencha uma referência real de recebimento. O aplicativo não verifica comprovantes nem converte moedas automaticamente.

Os dados financeiros são armazenados em `~/.cortesbylrm/finance.sqlite3` (ou no diretório escolhido em `CORTESBYLRM_DATA`). Faça backup dessa pasta junto com os projetos. Não envie seus extratos ao GitHub.

## Segurança
- O aplicativo inicia **somente em 127.0.0.1** e não possui autenticação. Não publique diretamente em IP público nem abra a porta no roteador.
- Upload de vídeo limitado a 512 MiB e duração máxima de 4h; corte máximo de 180s.
- Somente arquivos locais, sem download de material de terceiros.
- Não comitar vídeos, contratos privados, tokens nem credenciais no repositório público.
- O uso comercial de vídeos exige direitos/autorizações adequados, e cada rede tem regras próprias de monetização.

## Onde estamos
- [Plano de execução e próximas rodadas](docs/PLANO_STUDIO.md)
- [Histórico do pipeline inicial P0](docs/P0.md)
- [Pull request do pipeline P0](https://github.com/lrm-lgtm/CortesByLRM/pull/1)

**Foco:** primeiro um corte utilizável e validado, depois IA automática, lotes e monitoramento de lives.

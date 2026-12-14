# Plano executivo — CortesByLRM Studio

## Princípio
Objetivo financeiro: cobrar por serviços de edição e participar somente de campanhas de cortes autorizadas. O editor é uma ferramenta para produzir e revisar; visualizações não equivalem a receita.

## Estado atual (entrega V0.2)
Implementado nesta branch:
- Interface web responsiva, local, com biblioteca e player.
- Upload de mídia local MP4/MOV/MKV/WEBM (máximo 512 MiB, máximo 4h).
- Cadastro da base de direitos e referência da autorização **não verificada automaticamente**.
- Importação de SRT UTF-8 (máximo 2 MiB).
- Timeline com início/fim, seleção por marcador do player e até 180s por corte.
- Sugestões heurísticas baseadas em texto SRT. **Não é seleção por IA/LLM**.
- Enquadramento 9:16: encaixar ou preencher com ajuste horizontal.
- Editor de texto das legendas importadas e prévia aproximada.
- Persistência JSON de projetos no armazenamento local.
- Fila de exportação FFmpeg (um trabalho simultâneo) e legenda ASS embutida.
- Download do MP4 depois de gerar.
- Teste de integração com arquivo de vídeo sintético, quando FFmpeg está presente no runner.

Limites:
- O navegador ainda não recorta vídeos por um motor de timeline completo.
- Não há upload por URL, sincronização em nuvem, edição multifaixa, música, revisão automatizada de direitos, autenticação remota, publicação automática, histórico financeiro integrado, IA de transcrição ou monitoramento de lives.
- Se a página for fechada, o trabalho de renderização pode continuar enquanto o processo local existir, mas a interface não possui reanexação automática ao job após reabrir.
- O formato MKV/MOV pode não ter prévia em alguns navegadores; FFmpeg ainda pode exportar.
- O campo de autorização é autodeclarado e a confirmação editorial não substitui permissão legal.
- O servidor é apenas localhost, não deve ser exposto à internet sem autenticação/proxy seguro.

## Ordem das próximas rodadas

### R0: validar produto mínimo
- [x] Backend com APIs de projetos e exportação
- [x] Interface com player, timeline, revisão, legenda e biblioteca
- [x] Job assíncrono e MP4 legendado
- [ ] CI com teste de exportação concluído no GitHub
- [ ] Inspeção humana da saída de vídeo real

### R1: edição útil no dia a dia
- [x] Integração **opcional** com whisper.cpp local: extrair WAV com FFmpeg, gerar SRT, importar no editor e proteger substituição das legendas.
- [ ] Transcrição real validada com modelo de fala português instalado na máquina-alvo (CI valida apenas integração com stub).
- [ ] Pipeline de diarização opcional.
- Separação por palavras e estilos de legendas, incluindo revisão de tempos.
- Reenquadramento manual por região no player e presets prontos.
- Histórico de exportações persistente e retomada segura de jobs.
- Refatorar o controle financeiro para uma única entidade por recebimento e estados de transição.

### R2: produção em lotes
- Seleção assistida de momentos com contextualização e revisão.
- Fila robusta com stop/retry e persistência.
- Produção de 5–15 clipes do mesmo material, evitando trechos duplicados.
- Indicadores de tempo por corte, custos e qualidade.

### R3: negócio e monetização
- [x] Controle local SQLite de publicações e campanhas informadas manualmente.
- [x] Status por registro: estimado → aprovado → recebido, ou rejeitado.
- [x] Evita contagem duplicada quando um registro muda de status.
- [x] Identificação de recebimentos com referência obrigatória.
- [x] Painel web de valores estimados, aprovados e efetivamente recebidos.
- [ ] Cadastro de regulamentos, vigência, direitos e orçamento de cada campanha.
- [ ] Cadastro de clientes, trabalhos, valores contratados, custos e lucratividade líquida.
- [ ] Integrações com métricas das plataformas e conciliação bancária.
- [ ] Exportar relatórios para CSV/PDF.

### R4: monitor de lives (referência visual recebida)
- **Somente canais com consentimento ou autorização compatível**.
- Detectar lives via APIs e métodos permitidos; observar limites das plataformas.
- Capturar blocos de 15 minutos se o titular permitir.
- Rotação do armazenamento, quotas e logs; interromper por limite de disco.
- Indexação, transcrição e envio de sugestões para revisão no Studio.

## Gate do negócio
- Primeira receita paga rastreável = validação do modelo.
- Não comprar anúncios, cursos ou software premium durante a validação.
- Não assumir que qualquer corte de Marçal, Cariani ou terceiros é legalmente monetizável.
- Separar receita estimada, aprovada e efetivamente recebida; custos antes do lucro.

## Segurança e aceite
- Sem dados privados no repositório público; vídeos e tokens fora do Git.
- Validação de tipo de mídia via FFprobe e limites de upload.
- Servidor vinculado a 127.0.0.1; sem API remota pública.
- Nenhum download externo não autorizado; sem shell injection.
- Revisão editorial exigida antes de exportar.
- Testes de intervalo, legenda, autorização declarada, upload e saída FFmpeg.

## Transcrição (R1 experimental)
- Requer um executável `whisper-cli` e um modelo GGML **multilíngue** instalado pelo operador.
- Configurar `CORTESBYLRM_WHISPER_MODEL` com o caminho absoluto do modelo; opcionalmente `CORTESBYLRM_WHISPER_CLI`.
- O editor habilita o botão de transcrição apenas quando ambos estão disponíveis.
- Máximo de 15 minutos por arquivo na integração beta. Arquivos maiores exigirão segmentação futura.
- O job gera WAV PCM mono de 16 kHz, executa `whisper-cli -m MODELO -f AUDIO -l pt -osrt -of PREFIXO` e reabre as legendas editáveis.
- Com legendas existentes, é necessário confirmar substituição; resultados precisam ser revisados para nomes, pontuação e tempos.
- Não há download automático de modelos, nem inferência garantida sem executável/modelo instalados.

## Operação financeira V0.4
- A página **Monetização** registra URL, plataforma, campanha, métricas e valor em BRL.
- A chave de unicidade é (plataforma, URL, campanha): uma publicação na mesma campanha só pode constar uma vez.
- Atualizações de status modificam o registro, sem criar novas receitas para o mesmo pagamento.
- Estimado e aprovado são valores em andamento; o total **Recebido** soma apenas os registros classificados como pagos.
- Valor recebido exige uma referência de pagamento informada manualmente. O aplicativo não confere extratos ou comprovantes.
- O SQLite é armazenado em `~/.cortesbylrm/finance.sqlite3` por padrão, fora do GitHub público.
- Não há cálculo de impostos, margens, conversão USD→BRL ou sincronização automática de views nesta versão.

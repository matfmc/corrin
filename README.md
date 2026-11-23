# Corrin

Painel web local que mostra, ao vivo, o que os programas de coleta e processamento do SEI do
ICMBio estão fazendo: [Omnius](https://github.com/matfmc/omnius) (navegação e coleta),
[Agamemnon](https://github.com/matfmc/agamemnon) (coleta por caixa e processamentos) e
[Patroclos](https://github.com/matfmc/patroclos) (lacunas do GAIJUL). Serve para quem está no
escritório acompanhar uma rodada sem ler uma janela de comando.

```
programa ──diga("página 12 de 20", feitos=1200, total=1983)──┬─> janela de comando (linha simples)
                                                             └─> logs/eventos-AAAA-MM-DD.jsonl
                                                                        │ (só leitura)
                                                              Corrin ───┴─> página, /estado.txt
```

O painel é **só de leitura**, de ponta a ponta. Ele lê arquivos de log; não fala com os
programas, não inicia nem para nada, só atende `GET` e só responde a este computador
(`127.0.0.1`). Login, pasta de salvamento e qualquer escolha continuam na janela de cada
programa. Se o painel cair, as coletas seguem.

## Rodar

Requer Python 3.12+ e [uv](https://docs.astral.sh/uv/). Não tem dependências.

```powershell
uv sync
.\scripts\abrir-painel.ps1          # janela própria + página em http://127.0.0.1:8765
.\scripts\abrir-painel.ps1 -Demo    # rodadas simuladas, dados fictícios, porta 8766
```

Ou direto: `uv run corrin [--abrir] [--demo] [--porta N] [--config arquivo.toml]`.

| Endereço | O que entrega |
|---|---|
| `/` | A página: um cartão por projeto e as rodadas recentes |
| `/estado.txt` | O mesmo retrato em texto puro, para terminal ou para um agente ler |
| `/api/estado` | O retrato em JSON, que a página desenha |

Para saber como está uma rodada sem abrir o navegador (é assim que o Claude confere):

```powershell
curl.exe -s http://127.0.0.1:8765/estado.txt
```

## O que a página mostra

Há dois tipos de projeto. O **agente** (Agamemnon, Patroclos) tem um trabalho a fazer e ganha
um cartão. O **motor** (Omnius) navega no SEI a serviço dos agentes: não ganha cartão de
andamento, para a mesma rodada não aparecer duas vezes. O que ele faz para um agente aparece
dentro do cartão desse agente: uma linha "Motor" (situação, requisições, erros, caixa), as
linhas do motor no terminal do agente, marcadas com o nome dele, e o andamento do motor
enquanto o agente só espera. A janela de comando é curta de propósito; o painel é onde fica
o máximo de informação (até 1.500 linhas por rodada).

Cada agente tem um cartão com a situação (rodando, concluído, parou com erro, sem sinal,
parado), a tarefa em palavras simples, a caixa do SEI em uso (em destaque quando não é a
padrão), o andamento com barra, velocidade e previsão, as etapas, os contadores próprios do
trabalho, onde está salvando e um **terminal embutido** com as mesmas linhas da janela de
comando. Embaixo, as rodadas das últimas 24 horas. O botão "Modo TV" aumenta tudo, para
uma tela vista de longe.

Enquanto a rodada anda, o cartão mostra também uma linha por sessão, com o que cada uma faz
naquele momento, e o ritmo dos totais que o programa informa (documentos/s, MB/s): o dos
últimos 30 segundos durante a rodada e a média quando ela para.

A faixa **Motor** mostra a configuração do Omnius, só para leitura:

- **Configuração geral:** o que vale quando nada é pedido (endereço do SEI, caixa, pausa entre
  requisições, caixas extras, pasta de dados, se há login guardado, versão). É o próprio
  Omnius que a publica em `logs/motor.json`, sem segredos: o painel não lê o `.env`.
- **Como cada agente usou:** a caixa da última rodada de cada agente e o que ele usou de
  diferente do geral, em destaque.
- **Rodada direta:** quando o Omnius roda sozinho, sem agente, é aqui que ela aparece.

Nada disso se edita pela página. Para mudar a configuração, use o `.env` do Omnius ou as
opções da linha de comando; `uv run omnius config` mostra e republica o que está valendo.

"Sem sinal" aparece quando uma rodada começou, não avisou que terminou e ficou calada por
mais de 3 minutos (ou o tempo que ela mesma declarar). É uma dedução pelo silêncio: pode ser
travamento, janela fechada ou só uma etapa demorada.

## Ligar um programa ao painel

O contrato é o arquivo [`corrin/diario.py`](corrin/diario.py), que cada projeto copia (não há
dependência entre os projetos). O programa troca os `print` por `diga`:

```python
from .diario import Diario

diario = Diario("meuprograma", pasta_de_logs, tarefa="Baixar documentos da caixa X",
                caixa="X", caixa_padrao="Auto de Infração", unidade="documentos",
                etapas=["Entrar no SEI", "Baixar", "Conferir"])
diario.inicio("entrando no SEI", etapa=0)
diario.andamento("documento 12 de 300 baixado", etapa=1, feitos=12, total=300)
diario.diga("PDF sem texto", nivel="aviso", contadores={"sem texto": 4})
diario.fim("300 documentos baixados", feitos=300, total=300)
```

`diga` escreve uma linha na janela. `andamento` é para o que se repete: na janela, uma linha
só, que se atualiza no lugar, com barra e porcentagem, para a janela não virar uma lista sem
fim. No arquivo as duas gravam um evento por chamada, então o painel vê tudo.

Quem chama outro programa como motor passa `diario.para_filho()` no ambiente do processo
filho. O diário do motor herda de quem é o trabalho, e o painel o mostra dentro do cartão do
agente. No `corrin.toml`, o motor leva `tipo = "motor"`.

Só o texto é obrigatório. Sem números a rodada aparece apenas como terminal; com `feitos` e
`total` ganha barra, velocidade e previsão. O painel não sabe o que é um auto de infração ou
uma caixa: mostra o que o evento diz, então um tipo novo de coleta não pede mudança na página.
A lista completa dos campos está no começo do `diario.py`.

Depois, acrescente uma `[[fonte]]` no [`corrin.toml`](corrin.toml) com a pasta de logs do
programa. A ordem das fontes é a ordem dos cartões.

**Programa que não conhece o painel:** aponte uma fonte para o log de texto dele
(`padrao = "*.log"`). Ele aparece só como terminal, sem barra. O `scripts/loop.ps1` do
Patroclos pode entrar assim antes de ganhar o diário.

## Limites

- O painel lê arquivos **deste computador**. Um programa que roda em outra máquina só aparece
  se os logs dele chegarem aqui (pasta compartilhada) ou se houver um painel lá.
- O terminal embutido mostra tudo o que o programa imprime, inclusive números de processo.
  Por isso o painel atende só `127.0.0.1`; abrir para a rede do escritório é uma decisão à parte.
- Ao ligar, entram os arquivos mexidos nas últimas 24 horas; cada rodada guarda as últimas
  300 linhas. O log completo fica no arquivo do programa.

## Estrutura

| Caminho | O que é |
|---|---|
| `corrin/diario.py` | O contrato: como um programa conta o que está fazendo |
| `corrin/fontes.py` | Lê os arquivos de log à medida que crescem |
| `corrin/estado.py` | Monta o retrato (situação, velocidade, etapas) a partir dos eventos |
| `corrin/servidor.py` | Servidor HTTP da página e do retrato |
| `corrin/pagina.html` | A página, num arquivo só, sem nada da internet |
| `corrin/simular.py` | Rodadas fictícias da demonstração (e exemplo de uso do diário) |
| `corrin.toml` | As fontes: uma por projeto |

## Testes

```powershell
uv run pytest
```

Os testes usam dados fictícios e não vão à rede.

<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Command;

use OCA\LabExchangeDav\Scope\ScopeStore;
use Symfony\Component\Console\Command\Command;
use Symfony\Component\Console\Input\InputInterface;
use Symfony\Component\Console\Output\OutputInterface;

class ListScopes extends Command {
	public function __construct(private ScopeStore $scopes) {
		parent::__construct();
	}

	protected function configure(): void {
		$this->setName('lab_exchange_dav:list')
			->setDescription('List the default-off exchange DAV scopes');
	}

	protected function execute(InputInterface $input, OutputInterface $output): int {
		try {
			$output->writeln(json_encode($this->scopes->all(), JSON_UNESCAPED_SLASHES | JSON_PRETTY_PRINT));
			return Command::SUCCESS;
		} catch (\Throwable $e) {
			$output->writeln('<error>' . $e->getMessage() . '</error>');
			return Command::FAILURE;
		}
	}
}
